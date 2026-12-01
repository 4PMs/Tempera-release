"""The engine behind outbound notifications: sees alerts once, queues them per channel, sends with a rate limit and retries.

Modelled on ARTEX's `server/notifier.go`. What it keeps from there:
  - An alert becomes an *event* once (its id is unique), so rescanning never sends it twice. Deliveries are made for the channels that
    exist and match at that moment: a channel added later is not sent the past, and the alerts already there when the engine first
    looked are recorded but never sent (otherwise turning it on would announce every old alert).
  - Realtime channels send alerts of one rule in one Run as ONE message with a count, as the header bell does; digest channels send
    everything waiting as one message every N minutes. Both are the console's noise rules, so a chat room is not flooded either.
  - A token bucket per channel (not a counter reset every minute, which lets two bursts through at the boundary).
  - Failures are retried 1s, 5s, 30s apart, three tries in all; a permanent failure is not retried. Not sending because of a rate
    or length limit is not a failure and does not use up a try.
  - Everything that goes wrong is recorded on the delivery and shown in its history; nothing here can stop the loop.
"""

import logging
import threading
import time
from collections.abc import Callable
from datetime import datetime, timezone

from . import notify
from ..persistence.stores.base import StoreBase

log = logging.getLogger("tempera.notifier")

SETTING_ENABLED = "notify_enabled"
SETTING_BASE_URL = "notify_public_base_url"
SETTING_DIGEST_MINUTES = "notify_digest_interval_min"
SETTING_BASELINE = "notify_baseline_done"
DEFAULT_DIGEST_MINUTES = 30

TICK = 3.0
SCAN_EVERY = 20.0
# A claimed delivery that is never finished (the process died) comes due again after this long. It must outlast one send.
LEASE = 120.0
BACKOFF = (1.0, 5.0, 30.0)
MAX_ATTEMPTS = len(BACKOFF)
# Messages one channel sends per tick, and deliveries one tick looks at.
MESSAGES_PER_TICK = 5
CLAIM_LIMIT = 200
UNLIMITED_BURST = 50
DIGEST_CLAIM_LIMIT = 200


def snapshot_of(alert: dict) -> dict:
    return {"alert_id": alert["alert_id"], "rule_id": alert["rule_id"], "severity": alert["severity"], "run_id": alert["run_id"],
            "scenario": alert.get("scenario") or "", "model": alert.get("model") or "", "at": alert.get("timestamp") or ""}


def settings_of(store: StoreBase) -> dict:
    minutes = store.get_setting(SETTING_DIGEST_MINUTES, "")
    return {"enabled": store.get_setting(SETTING_ENABLED, "1") != "0", "public_base_url": store.get_setting(SETTING_BASE_URL, ""),
            "digest_minutes": int(minutes) if minutes.isdigit() and int(minutes) > 0 else DEFAULT_DIGEST_MINUTES}


def _group(deliveries: list[dict], base_url: str) -> list[tuple[notify.Item, list[dict]]]:
    """One item per (rule, Run), newest alert's time on it, with the deliveries it stands for."""
    groups: dict[tuple[str, str], tuple[notify.Item, list[dict]]] = {}
    for delivery in deliveries:
        snap = delivery["snapshot"]
        key = (snap["rule_id"], snap["run_id"])
        if key not in groups:
            link = f"{base_url.rstrip('/')}/analysis/{snap['run_id']}" if base_url else ""
            groups[key] = (notify.Item(snap["rule_id"], snap["severity"], snap["run_id"], snap.get("scenario", ""), 0, "", "", link), [])
        item, members = groups[key]
        item.count += 1
        item.at = max(item.at, snap.get("at", ""))
        if notify.SEVERITY_RANK.get(snap["severity"], 0) > notify.SEVERITY_RANK.get(item.severity, 0):
            item.severity = snap["severity"]
        members.append(delivery)
    return sorted(groups.values(), key=lambda pair: (-notify.SEVERITY_RANK.get(pair[0].severity, 0), pair[0].at))


class Notifier:
    def __init__(self, store: StoreBase, alert_source: Callable[[], list[dict]], clock: Callable[[], float] = time.monotonic):
        self.store = store
        self.alert_source = alert_source
        self.clock = clock
        self._buckets: dict[int, tuple[float, float]] = {}

    # ---- seeing alerts

    def scan(self) -> int:
        """Looks at the alerts nobody has handled, records the new ones and queues them for the channels that want them. Returns how many were new."""
        alerts = [alert for alert in self.alert_source() if alert.get("status", "new") == "new"]
        settings = settings_of(self.store)
        first = self.store.get_setting(SETTING_BASELINE) != "1"
        added = self.store.add_notification_events([snapshot_of(alert) for alert in alerts])
        if first:
            self.store.set_setting(SETTING_BASELINE, "1")
            return 0
        if not settings["enabled"]:
            return len(added)
        channels = [channel for channel in self.store.list_channels() if channel["enabled"]]
        for event in added:
            wanted = [channel["channel_id"] for channel in channels if notify.matches(notify.Filter.parse(channel["filter"]), event["snapshot"])]
            if wanted:
                self.store.add_deliveries(event["event_id"], wanted)
        return len(added)

    # ---- sending

    def _budget(self, channel: dict) -> int:
        """Messages the channel may send now: a bucket that fills at `rate_per_min` and holds one minute's worth."""
        rate = channel["rate_per_min"]
        if rate <= 0:
            return UNLIMITED_BURST
        now = self.clock()
        tokens, last = self._buckets.get(channel["channel_id"], (float(rate), now))
        tokens = min(float(rate), tokens + (now - last) * rate / 60.0)
        self._buckets[channel["channel_id"]] = (tokens, now)
        return int(tokens)

    def _spend(self, channel: dict, count: int) -> None:
        if channel["rate_per_min"] > 0:
            tokens, last = self._buckets[channel["channel_id"]]
            self._buckets[channel["channel_id"]] = (tokens - count, last)

    def step(self) -> None:
        """One round: sends what is due on every enabled channel. A channel that fails does not stop the others."""
        settings = settings_of(self.store)
        for channel in self.store.list_channels():
            if not channel["enabled"] or channel["kind"] not in notify.CHANNELS:
                continue
            try:
                self._step_channel(channel, settings)
            except Exception:  # noqa: BLE001 - a bug in one channel must not stop notifications on the others
                log.exception("notification channel %s failed", channel["name"])

    def _step_channel(self, channel: dict, settings: dict) -> None:
        if channel["mode"] == "digest":
            oldest = self.store.oldest_waiting(channel["channel_id"])
            if oldest is None or self._age_minutes(oldest) < settings["digest_minutes"]:
                return
            claimed = self.store.claim_deliveries(channel["channel_id"], DIGEST_CLAIM_LIMIT, LEASE)
            if claimed:
                self._send(channel, _group(claimed, settings["public_base_url"]), True, settings)
            return
        claimed = self.store.claim_deliveries(channel["channel_id"], CLAIM_LIMIT, LEASE)
        if not claimed:
            return
        groups = _group(claimed, settings["public_base_url"])
        allowed = min(self._budget(channel), MESSAGES_PER_TICK)
        for item, members in groups[allowed:]:
            self.store.defer_deliveries([m["delivery_id"] for m in members], "채널 전송 한도에 도달해 다음 순서로 미룹니다")
        for pair in groups[:allowed]:
            self._send(channel, [pair], False, settings)
            self._spend(channel, 1)

    @staticmethod
    def _age_minutes(created_at: str) -> float:
        try:
            return (datetime.now(timezone.utc) - datetime.fromisoformat(created_at)).total_seconds() / 60
        except ValueError:
            return float("inf")

    def _send(self, channel: dict, groups: list[tuple[notify.Item, list[dict]]], batch: bool, settings: dict) -> None:
        ids = [m["delivery_id"] for _, members in groups for m in members]
        attempts = max(m["attempts"] for _, members in groups for m in members)
        message = notify.Message([item for item, _ in groups], batch=batch, window_minutes=settings["digest_minutes"], home_url=settings["public_base_url"])
        try:
            kept = notify.CHANNELS[channel["kind"]].send(channel["config"], message)
        except notify.PermanentError as exc:
            self.store.fail_deliveries(ids, type(exc).__name__)
            return
        except Exception as exc:  # noqa: BLE001 - whatever a channel raises is a failed try, recorded
            if attempts >= MAX_ATTEMPTS:
                self.store.fail_deliveries(ids, type(exc).__name__)
            else:
                self.store.reschedule_deliveries(ids, BACKOFF[attempts - 1], type(exc).__name__)
            return
        sent = [m["delivery_id"] for _, members in groups[:kept] for m in members]
        left = [m["delivery_id"] for _, members in groups[kept:] for m in members]
        self.store.mark_sent(sent)
        if left:
            self.store.defer_deliveries(left, f"이 메시지가 채널 길이 상한에 도달해 앞의 {kept}건만 전송했고, 나머지는 다음 배치로 미룹니다")

    # ---- running

    def run(self, stop: threading.Event) -> None:
        last_scan = 0.0
        while not stop.wait(TICK):
            try:
                if self.clock() - last_scan >= SCAN_EVERY:
                    last_scan = self.clock()
                    self.scan()
                self.step()
            except Exception:  # noqa: BLE001 - the loop outlives anything a round can raise
                log.exception("notification round failed")

    def start(self) -> threading.Event:
        stop = threading.Event()
        threading.Thread(target=self.run, args=(stop,), name="notifier", daemon=True).start()
        return stop
