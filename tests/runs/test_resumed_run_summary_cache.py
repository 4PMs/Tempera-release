"""A Run the loader has already cached as terminal (completed/failed/stopped/interrupted), once a follow-up instruction
resumes it, must stop reporting that terminal status: /api/runs/{id}/summary, the Run list, and everything in the UI that
reads them (LiveRunPage's status, its composer placeholder, ApprovalMenu's "ended" gate) all come from this one value.

add_prompt's resume path (local_orchestrator.py) rewrites the SAME result.json/status.json files in place rather than
replacing them — which changes each file's own mtime but, on most filesystems, never the enclosing Run folder's mtime.
RunLoader.load_summary's in-memory fast path trusted the folder's mtime alone as proof nothing had changed, so a Run
once cached as terminal reported that forever after being resumed, even with the agent genuinely running again.
"""
import json
import tempfile
import time
import unittest
from pathlib import Path

from console.backend.runs.loader import RunLoader


class ResumedRunSummaryCache(unittest.TestCase):
    def test_a_resumed_run_is_not_served_its_stale_terminal_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            runs = Path(tmp)
            root = runs / "r1"
            root.mkdir()
            (root / "config.json").write_text(json.dumps({"environment": "qa", "model": "deepseek-flash"}), encoding="utf-8")
            (root / "result.json").write_text(json.dumps({"status": "completed", "actions": []}), encoding="utf-8")
            (root / "status.json").write_text(json.dumps({"state": "completed", "updated_at": "2026-01-01T00:00:00Z"}), encoding="utf-8")

            loader = RunLoader(runs)
            self.assertEqual(loader.load_summary(root).status, "completed")

            # The directory entry itself is untouched: only the two files already inside it are rewritten in place,
            # exactly as add_prompt's resume path does. A coarse filesystem clock can make this look instantaneous,
            # so nudge the clock forward enough that a real rewrite's mtime is unambiguously later.
            time.sleep(0.05)
            (root / "result.json").write_text(json.dumps({"status": "running", "continuation": True, "actions": []}), encoding="utf-8")
            (root / "status.json").write_text(json.dumps({"state": "running", "updated_at": "2026-01-01T00:05:00Z"}), encoding="utf-8")

            self.assertEqual(loader.load_summary(root).status, "running")


if __name__ == "__main__":
    unittest.main()
