"""Small, read-only Playwright mirror for local Run URLs."""
from __future__ import annotations

import json
import os
import queue
import shutil
import threading
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit


VIEWPORT = {"width": 1280, "height": 800}
NAVIGATION_TIMEOUT_MS = 10_000


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def mirror_url(url: object, allowed_hosts: set[str]) -> str | None:
    """Return an HTTP(S) URL on the Run's approved host, or None."""
    if not isinstance(url, str) or len(url) > 4096:
        return None
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return None
    if parsed.username or parsed.password or parsed.fragment:
        return None
    if parsed.hostname.lower() not in allowed_hosts:
        return None
    return url


class BrowserMirror:
    """Open the latest approved URL and publish one replaceable JPEG frame."""

    def __init__(self, root: Path, allowed_hosts: set[str]):
        self.root = root
        self.browser_root = root / "browser"
        self.browser_root.mkdir(parents=True, exist_ok=True)
        self.allowed_hosts = {host.lower() for host in allowed_hosts}
        self._work: queue.Queue[tuple[str, str] | None] = queue.Queue(maxsize=1)
        self._stop = threading.Event()
        self._last_requested: tuple[str, str] | None = None
        self._event_seq = 0
        self._thread = threading.Thread(target=self._run, name=f"browser-mirror-{root.name}", daemon=True)
        self._thread.start()

    def observe(self, action_key: object, url: object) -> None:
        target = mirror_url(url, self.allowed_hosts)
        if target is None:
            return
        item = (str(action_key), target)
        if item == self._last_requested:
            return
        self._last_requested = item
        try:
            self._work.get_nowait()
        except queue.Empty:
            pass
        try:
            self._work.put_nowait(item)
        except queue.Full:
            pass

    def close(self) -> None:
        self._stop.set()
        try:
            self._work.put_nowait(None)
        except queue.Full:
            pass
        self._thread.join(timeout=3)

    def _run(self) -> None:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            return
        try:
            with sync_playwright() as playwright:
                browser = self._launch(playwright)
                if browser is None:
                    return
                try:
                    context = browser.new_context(viewport=VIEWPORT)
                    page = context.new_page()
                    while not self._stop.is_set():
                        item = self._work.get()
                        if item is None:
                            break
                        action_key, url = item
                        self._capture(page, action_key, url)
                    context.close()
                finally:
                    browser.close()
        except Exception:
            # The mirror is optional: an unavailable browser must not stop a Run.
            return

    @staticmethod
    def _launch(playwright):
        for channel in ("msedge", "chrome"):
            try:
                return playwright.chromium.launch(channel=channel, headless=True)
            except Exception:
                continue
        try:
            return playwright.chromium.launch(headless=True)
        except Exception:
            pass
        for executable in (shutil.which("chromium"), shutil.which("chromium-browser")):
            if executable:
                try:
                    return playwright.chromium.launch(executable_path=executable, headless=True)
                except Exception:
                    continue
        return None

    def _capture(self, page, action_key: str, url: str) -> None:
        navigation_error = None
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=NAVIGATION_TIMEOUT_MS)
        except Exception as exc:
            # A timeout or target error still leaves a useful browser error page to inspect.
            navigation_error = str(exc)[:300]
        latest_tmp = self.browser_root / "latest.jpg.tmp"
        latest = self.browser_root / "latest.jpg"
        try:
            page.screenshot(path=str(latest_tmp), type="jpeg", quality=72)
            os.replace(latest_tmp, latest)
        except Exception:
            latest_tmp.unlink(missing_ok=True)
            return
        self._event_seq += 1
        timestamp = _now()
        record = {
            "kind": "browser",
            "seq": self._event_seq,
            "timestamp": timestamp,
            "action": "goto",
            "target": url,
            "attributes": {"payload": {
                "op": "goto", "url": url, "target": url,
                "viewport_size": VIEWPORT, "ok": navigation_error is None,
                "mirror_action_key": action_key,
            }},
        }
        if navigation_error:
            record["attributes"]["payload"]["error"] = navigation_error
        events = self.browser_root / "events.jsonl"
        with events.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
        marks = {"width": VIEWPORT["width"], "height": VIEWPORT["height"], "items": [], "url": page.url}
        marks_tmp = self.browser_root / "latest.json.tmp"
        marks_tmp.write_text(json.dumps(marks, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(marks_tmp, self.browser_root / "latest.json")
