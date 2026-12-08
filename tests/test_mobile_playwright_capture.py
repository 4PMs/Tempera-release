from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from tempera.mobile.playwright_capture import PlaywrightAndroidCapture
from tempera.mobile.runner import _record_capture_progress


class PlaywrightCaptureTests(unittest.TestCase):
    def test_physical_device_serial_is_blocked_before_subprocess(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            with patch("tempera.mobile.playwright_capture.subprocess.run") as run:
                result = PlaywrightAndroidCapture().capture_foreground("physical-device-id", Path(temporary))
        self.assertEqual(result.status, "blocked")
        run.assert_not_called()

    def test_emulator_capture_keeps_only_hash_and_opaque_id(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            output_dir = Path(temporary)

            def fake_run(command, **_kwargs):
                Path(command[command.index("--output") + 1]).write_bytes(b"\x89PNG\r\n\x1a\nimage")
                return SimpleNamespace(returncode=0)

            with patch("tempera.mobile.playwright_capture.subprocess.run", side_effect=fake_run):
                result = PlaywrightAndroidCapture().capture_foreground("emulator-5554", output_dir)

            self.assertEqual(result.status, "captured")
            self.assertRegex(result.capture_id, r"^emulator-[a-f0-9]{16}$")
            self.assertIsNotNone(result.sha256)
            self.assertTrue((output_dir / f"{result.capture_id}.png").is_file())

    def test_progress_event_never_includes_a_device_serial_or_image_path(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            capture = SimpleNamespace(capture_id="emulator-0123456789abcdef", phase="app_foreground", status="captured")
            _record_capture_progress(Path(temporary), capture)
            row = json.loads((Path(temporary) / "mobile-progress.jsonl").read_text(encoding="utf-8"))
        self.assertEqual(row["event"], "mobile_screen_capture")
        self.assertEqual(row["capture_id"], capture.capture_id)
        self.assertNotIn("serial", json.dumps(row))
        self.assertNotIn("path", json.dumps(row))


if __name__ == "__main__":
    unittest.main()
