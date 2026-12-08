"""In-process cancellation causes, steer queue, and lightweight HTTP control channel for a running Agent."""
from __future__ import annotations

import hmac
import json
import os
import secrets
import tempfile
import threading
from collections import deque
from collections.abc import Callable
from enum import Enum
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class AbortCause(str, Enum):
    PAUSED_BY_USER = "paused_by_user"
    STOPPED_BY_USER = "stopped_by_user"
    SHUTDOWN = "shutdown"
    STEERED_BY_OPERATOR = "steered_by_operator"
    TIMEOUT = "timeout"


class RunControlChannel:
    """Thread-safe cooperative control channel with optional localhost HTTP listener."""

    def __init__(self, control_file: Path | None = None) -> None:
        self._lock = threading.Lock()
        self._cancel_event = threading.Event()
        self.wake_event = threading.Event()
        self._abort_cause: AbortCause | None = None
        self._steer_queue: deque[str] = deque()
        self._abort_hooks: set[Callable[[], None]] = set()
        self._control_file = Path(control_file) if control_file is not None else None
        self._token = secrets.token_urlsafe(24)
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        if self._control_file is not None:
            self._start_http_server()

    def _start_http_server(self) -> None:
        channel = self
        expected_auth = f"Bearer {self._token}"

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                return

            def do_POST(self) -> None:  # noqa: N802
                auth = self.headers.get("Authorization", "")
                if not hmac.compare_digest(auth, expected_auth):
                    self.send_response(HTTPStatus.UNAUTHORIZED)
                    self.end_headers()
                    return
                length = int(self.headers.get("Content-Length") or "0")
                raw = self.rfile.read(min(length, 65536)) if length > 0 else b"{}"
                try:
                    body = json.loads(raw.decode("utf-8")) if raw else {}
                except (UnicodeDecodeError, ValueError):
                    body = {}
                if self.path == "/control/pause":
                    channel.cancel(AbortCause.PAUSED_BY_USER)
                    self._reply_json(HTTPStatus.OK, {"ok": True, "cause": AbortCause.PAUSED_BY_USER.value})
                elif self.path == "/control/stop":
                    channel.cancel(AbortCause.STOPPED_BY_USER)
                    self._reply_json(HTTPStatus.OK, {"ok": True, "cause": AbortCause.STOPPED_BY_USER.value})
                elif self.path == "/control/steer":
                    text = str((body or {}).get("text") or "").strip()
                    if not text:
                        self._reply_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "empty_steer"})
                        return
                    channel.push_steer(text)
                    self._reply_json(HTTPStatus.OK, {"ok": True})
                else:
                    self._reply_json(HTTPStatus.NOT_FOUND, {"ok": False})

            def _reply_json(self, code: HTTPStatus, payload: dict) -> None:
                data = json.dumps(payload).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        server.daemon_threads = True
        port = server.server_address[1]
        self._server = server
        self._thread = threading.Thread(target=server.serve_forever, daemon=True, name="tempera-control-http")
        self._thread.start()
        if self._control_file is not None:
            self._write_endpoint_file(f"http://127.0.0.1:{port}")

    def _write_endpoint_file(self, url: str) -> None:
        assert self._control_file is not None
        self._control_file.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps({"url": url, "token": self._token}, ensure_ascii=False)
        fd, tmp_name = tempfile.mkstemp(prefix=".control-", suffix=".tmp", dir=str(self._control_file.parent))
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
                handle.flush()
            os.replace(tmp_path, self._control_file)
        finally:
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass

    def register_abort_hook(self, hook: Callable[[], None]) -> None:
        call_now = False
        with self._lock:
            if self._cancel_event.is_set():
                call_now = True
            else:
                self._abort_hooks.add(hook)
        if call_now:
            try:
                hook()
            except Exception:
                pass

    def unregister_abort_hook(self, hook: Callable[[], None]) -> None:
        with self._lock:
            self._abort_hooks.discard(hook)

    def cancel(self, cause: AbortCause = AbortCause.STOPPED_BY_USER) -> None:
        with self._lock:
            if self._abort_cause is None:
                self._abort_cause = cause
            self._cancel_event.set()
            self.wake_event.set()
            hooks = list(self._abort_hooks)
        for hook in hooks:
            try:
                hook()
            except Exception:
                pass

    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    def abort_cause(self) -> AbortCause | None:
        with self._lock:
            return self._abort_cause

    def push_steer(self, text: str) -> None:
        cleaned = text.strip()
        if not cleaned:
            return
        with self._lock:
            self._steer_queue.append(cleaned)
            self.wake_event.set()

    def has_steer(self) -> bool:
        with self._lock:
            return bool(self._steer_queue)

    def drain_steers(self) -> list[str]:
        with self._lock:
            items = list(self._steer_queue)
            self._steer_queue.clear()
            return items

    def close(self) -> None:
        if self._server is not None:
            try:
                self._server.shutdown()
                self._server.server_close()
            except OSError:
                pass
            self._server = None
        if self._control_file is not None and self._control_file.exists():
            try:
                self._control_file.unlink()
            except OSError:
                pass
