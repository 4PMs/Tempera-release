"""Narrow Playwright Android screenshot bridge for the training emulator.

This is deliberately capture-only.  It never sends shell text, touches UI
elements, reads application data, or accepts a physical-device serial.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import uuid
from dataclasses import dataclass
from pathlib import Path

from .contracts import MobileScreenCapture


_REPOSITORY_ROOT = Path(__file__).resolve().parents[5]


@dataclass(frozen=True)
class PlaywrightAndroidCapture:
    # The Runner is launched with the per-Run directory as its working
    # directory, so this must not rely on a relative `scripts/` path.
    command: tuple[str, ...] = ("node", str(_REPOSITORY_ROOT / "scripts" / "mobile_playwright_capture.mjs"))
    timeout_seconds: int = 25

    def capture_foreground(self, serial: str, evidence_dir: Path) -> MobileScreenCapture:
        if not serial.startswith("emulator-"):
            return MobileScreenCapture("", "app_foreground", "blocked")
        capture_id = f"emulator-{uuid.uuid4().hex[:16]}"
        evidence_dir.mkdir(parents=True, exist_ok=True)
        output = evidence_dir / f"{capture_id}.png"
        command = [*self.command, "--serial", serial, "--output", str(output)]
        # The Console container uses the same deployment-owned ADB endpoint
        # as the read-only adapter.  It is never supplied by a Run request.
        host = os.environ.get("TEMPERA_ADB_SERVER_HOST")
        port = os.environ.get("TEMPERA_ADB_SERVER_PORT")
        if host:
            command.extend(("--adb-host", host))
        if port:
            command.extend(("--adb-port", port))
        try:
            completed = subprocess.run(
                command,
                check=False, shell=False, capture_output=True, text=True,
                timeout=self.timeout_seconds,
            )
        except (OSError, subprocess.TimeoutExpired):
            return MobileScreenCapture(capture_id, "app_foreground", "unavailable")
        if completed.returncode != 0 or not output.is_file() or output.stat().st_size > 8 * 1024 * 1024:
            output.unlink(missing_ok=True)
            return MobileScreenCapture(capture_id, "app_foreground", "unavailable")
        body = output.read_bytes()
        if not body.startswith(b"\x89PNG\r\n\x1a\n"):
            output.unlink(missing_ok=True)
            return MobileScreenCapture(capture_id, "app_foreground", "unavailable")
        return MobileScreenCapture(capture_id, "app_foreground", "captured", hashlib.sha256(body).hexdigest())
