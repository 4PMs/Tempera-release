import tempfile
import unittest
from pathlib import Path


class RoeRsBenchmarkModeSkipsScreener(unittest.TestCase):
    """Console Runs use the operator-controlled passthrough path; ROE-RS is not constructed."""

    def _config(self, directory, masking_mode, run_profile="assessment", approved=False):
        from apps.console.backend.runs.local_orchestrator import LocalOrchestrator

        root = Path(directory)
        orchestrator = LocalOrchestrator(root / "runs", root / "keys")
        saved, _ = orchestrator._build_config(root / "run", {
            "model": "deepseek-chat", "provider": "deepseek", "provider_api_key": "abcdefgh",
            "target_url": "http://127.0.0.1:8000", "run_profile": run_profile,
            "roe_rs_masking_mode": masking_mode, "roe_tier": "basic",
            "roe_rs_benchmark_approved": approved,
        })
        return saved["_config"]

    def test_benchmark_mode_disables_the_screener(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self._config(directory, "benchmark", run_profile="benchmark", approved=True)
            self.assertFalse(config["roe_rs"]["enabled"])
            self.assertEqual(config["response_filter"], "passthrough")

    def test_fast_mode_keeps_console_passthrough(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self._config(directory, "fast")
            self.assertEqual(config["response_filter"], "passthrough")
            self.assertNotIn("roe_rs", config)

    def test_full_mode_keeps_console_passthrough(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self._config(directory, "full")
            self.assertEqual(config["response_filter"], "passthrough")
            self.assertNotIn("roe_rs", config)


if __name__ == "__main__":
    unittest.main()
