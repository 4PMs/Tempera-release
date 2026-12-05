import tempfile
import unittest
from pathlib import Path


class RoeRsBenchmarkModeSkipsScreener(unittest.TestCase):
    """Console Runs bind the requested protected mode; disabled remains fail-closed."""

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

    def test_benchmark_mode_can_bind_the_protected_fast_filter(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self._config(directory, "fast", run_profile="benchmark", approved=True)
            self.assertTrue(config["roe_rs"]["enabled"])
            self.assertEqual(config["roe_rs"]["masking_mode"], "fast")
            self.assertEqual(config["configuration_contract"]["effective"]["response_filter"], "roe_rs")

    def test_disabled_mode_is_recorded_as_metadata_only(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self._config(directory, "disabled")
            self.assertEqual(config["roe_rs_masking_mode"], "disabled")
            self.assertEqual(config["configuration_contract"]["effective"]["response_filter"], "metadata_only")
            self.assertNotIn("roe_rs", config)

    def test_full_mode_binds_the_protected_filter(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self._config(directory, "full")
            self.assertEqual(config["roe_rs"]["masking_mode"], "full")
            self.assertTrue(config["roe_rs"]["enabled"])


if __name__ == "__main__":
    unittest.main()
