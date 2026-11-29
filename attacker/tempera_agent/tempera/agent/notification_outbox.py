"""Durable Finding notification events, retries and explicit webhook dispatch."""
from __future__ import annotations

import hashlib
import time
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import requests

from tempera.agent.notify import one_line, truncate_bytes
from tempera.agent.offensive_review import _redact
from tempera.db.tasks import TaskStore

Sender = Callable[[dict, str], None]


def _channel_key(url: str) -> str:
    if not isinstance(url, str):
        raise TypeError("webhook URL must be text")
    parsed = urlsplit(url)
    if (parsed.scheme not in ("http", "https") or not parsed.hostname
            or parsed.username is not None or parsed.fragment
            or parsed.scheme == "http" and parsed.hostname not in
            ("localhost", "127.0.0.1", "::1")):
        raise ValueError("webhook requires HTTPS or loopback HTTP")
    return hashlib.sha256(url.encode()).hexdigest()


def send_webhook(url: str, payload: dict, idempotency_key: str,
                 *, authorization: str | None = None) -> None:
    _channel_key(url)
    if authorization is not None and ("\r" in authorization or "\n" in authorization):
        raise ValueError("invalid webhook authorization")
    session = requests.Session()
    session.trust_env = False
    headers = {"Content-Type": "application/json", "Idempotency-Key": idempotency_key}
    if authorization:
        headers["Authorization"] = authorization
    try:
        with session.post(url, json=payload, headers=headers, timeout=10,
                          allow_redirects=False) as response:
            if not 200 <= response.status_code < 300:
                raise ValueError(f"webhook returned HTTP {response.status_code}")
    except requests.RequestException:
        raise ValueError("webhook transport failed") from None
    finally:
        session.close()


def _payload(row) -> dict:
    message = truncate_bytes(
        f"[Tempera Finding #{row['finding_id']}] {one_line(_redact(row['name']), 120)}\n"
        f"Severity: {row['severity']}\nStatus: {row['status']}\n"
        f"{one_line(_redact(row['summary']), 1200)}", 4096)
    return {"event_id": row["id"], "kind": row["kind"],
            "finding_id": row["finding_id"], "message": message}


def list_outbox(run_dir: Path) -> list[dict]:
    store = TaskStore(Path(run_dir) / "tasks.sqlite3", readonly=True)
    with store._connect(write=False) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                          "AND name='notification_events'").fetchone():
            return []
        return [dict(row) for row in db.execute(
            "SELECT e.id,e.finding_id,e.kind,e.status,e.created_at,d.channel_key,"
            "d.state,d.attempts,d.next_at,d.last_error FROM notification_events e "
            "LEFT JOIN notification_deliveries d ON d.event_id=e.id ORDER BY e.id,d.id")]


def dispatch_due(run_dir: Path, url: str, sender: Sender, *, now: float | None = None,
                 limit: int = 20) -> dict:
    """Claim due events once, then call the supplied sender outside the DB lock."""
    channel_key = _channel_key(url)
    if not callable(sender) or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("sender and dispatch limit are required")
    at = time.time() if now is None else float(now)
    store = TaskStore(Path(run_dir) / "tasks.sqlite3")
    with store._connect() as db:
        db.execute("INSERT OR IGNORE INTO notification_deliveries(event_id,channel_key) "
                   "SELECT id,? FROM notification_events", (channel_key,))
        rows = [dict(row) for row in db.execute(
            "SELECT d.id AS delivery_id,d.attempts,e.* FROM notification_deliveries d "
            "JOIN notification_events e ON e.id=d.event_id WHERE d.channel_key=? "
            "AND ((d.state IN ('pending','retry') AND d.next_at<=?) "
            "OR (d.state='sending' AND d.lease_until<=?)) ORDER BY e.id LIMIT ?",
            (channel_key, at, at, limit))]
        for row in rows:
            token = uuid4().hex
            row["lease_token"] = token
            db.execute("UPDATE notification_deliveries SET state='sending',attempts=attempts+1,"
                       "lease_token=?,lease_until=? WHERE id=?",
                       (token, at + 60, row["delivery_id"]))
    results = []
    for row in rows:
        key = f"tempera:{channel_key}:{row['id']}"
        try:
            sender(_payload(row), key)
            state, error = "sent", ""
        except Exception as exc:  # noqa: BLE001 - transport errors may contain credentials.
            state, error = ("failed" if row["attempts"] + 1 >= 5 else "retry"), type(exc).__name__
        delay = min(3600, 30 * 2 ** row["attempts"]) if state == "retry" else 0
        with store._connect() as db:
            db.execute("UPDATE notification_deliveries SET state=?,next_at=?,lease_token=NULL,"
                       "lease_until=NULL,last_error=? WHERE id=? AND lease_token=?",
                       (state, at + delay, error, row["delivery_id"], row["lease_token"]))
        results.append({"event_id": row["id"], "state": state, "attempts": row["attempts"] + 1})
    return {"channel_key": channel_key, "deliveries": results}


def run_scheduler(run_dir: Path, url: str, sender: Sender, stop, *, interval: float = 30) -> None:
    if not 1 <= interval <= 3600:
        raise ValueError("scheduler interval must be 1 to 3600 seconds")
    while not stop.is_set():
        dispatch_due(run_dir, url, sender)
        stop.wait(interval)
