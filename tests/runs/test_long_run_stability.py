"""The long-run stability harness must itself pass its own gates.

Runs the real harness as a subprocess (fresh process, so RSS/tracemalloc belong to the soak
alone) for one short cycle of every scenario. This checks the harness wiring, the runtime
paths it covers, and that a clean run is reported as clean; the multi-hour verification is
the CLI run documented in docs/guides/long-run-stability.md, not a unit test.
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCENARIOS = {"throughput", "heartbeat", "stop_churn", "pause_resume", "timeout", "restart", "stall"}


class LongRunStabilityHarness(unittest.TestCase):
    def test_a_short_soak_covers_every_scenario_and_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            report_dir = Path(tmp) / "soak"
            completed = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "soak" / "long_run_stability.py"),
                 "--cycles", "7", "--warmup", "1",
                 "--intents", "6", "--batch", "3", "--workers", "2",
                 "--work-ms", "1", "--long-work-ms", "60", "--sample-ms", "10",
                 "--cycle-timeout", "90",
                 "--max-retained-kib-per-cycle", "8192", "--max-rss-growth-mb", "512",
                 "--report-dir", str(report_dir)],
                cwd=ROOT, capture_output=True, text=True, timeout=300,
            )
            self.assertEqual(completed.returncode, 0, completed.stdout + "\n" + completed.stderr)

            reports = list(report_dir.glob("*/report.json"))
            self.assertEqual(len(reports), 1, completed.stdout)
            report = json.loads(reports[0].read_text(encoding="utf-8"))

            self.assertTrue(report["summary"]["ok"], report["gates"])
            self.assertEqual({cycle["scenario"] for cycle in report["cycles"]}, SCENARIOS)
            self.assertFalse(any(cycle["duplicate_claims"] for cycle in report["cycles"]))
            self.assertFalse(any(cycle["unsettled_intents"] for cycle in report["cycles"]))

            by_name = {gate["name"]: gate for gate in report["gates"]}
            for name in ("cycles_terminated", "no_duplicate_work", "threads_bounded",
                         "memory_retained_per_cycle", "sqlite_integrity"):
                self.assertIn(name, by_name)
                self.assertTrue(by_name[name]["passed"], by_name[name])


if __name__ == "__main__":
    unittest.main()
