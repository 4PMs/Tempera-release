"""The evaluation harness wiring, with the scripted stand-in. Says nothing about any real model."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.benchmark import run_assessment_eval as harness


class EvalHarness(unittest.TestCase):
    def test_scripted_run_reports_wiring_but_claims_no_score(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = harness.main(["--provider", "scripted", "--out", str(Path(tmp) / "r.json")])
        self.assertIn("SCRIPTED", report["model_kind"])
        self.assertNotIn("recall", report["summary"])
        run = report["runs"][0]
        self.assertEqual(run["planted_found"], harness.PLANTED)       # the stand-in reads them; that proves the plumbing only
        self.assertEqual(run["unplanted_reported"], [])
        self.assertTrue(run["objectives"] and run["tokens_by_role"].get("strategy"))

    def test_a_real_provider_without_a_key_is_refused(self):
        with patch.dict("os.environ", {}, clear=False):
            import os
            os.environ.pop("DEEPSEEK_API_KEY", None)
            with self.assertRaises(SystemExit) as raised:
                harness.build_provider("deepseek", None, None)
        self.assertIn("Console", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
