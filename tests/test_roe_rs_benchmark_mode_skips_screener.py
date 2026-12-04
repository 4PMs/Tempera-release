import tempfile
import unittest
from pathlib import Path


class RoeRsBenchmarkModeSkipsScreener(unittest.TestCase):
    """roe_rs.enabled was hardcoded True in LocalOrchestrator._build_config, so every Run called
    the local Ollama screener (default qwen3:4b) regardless of masking_mode, and any Run where
    that screener was unreachable failed its responses closed (response_filter.py: "fail closed
    on any model or masking failure"). On the already fully-gated benchmark path (run_profile ==
    "benchmark", roe_rs_benchmark_approved == True, loopback-only target - see _operator_inputs),
    the screener is now skipped entirely instead of run permissively, so a benchmark Run has no
    Ollama dependency. Every other masking_mode keeps calling the screener as before."""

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
        return saved["_config"]["roe_rs"]

    def test_benchmark_mode_disables_the_screener(self):
        with tempfile.TemporaryDirectory() as directory:
            roe_rs = self._config(directory, "benchmark", run_profile="benchmark", approved=True)
            self.assertFalse(roe_rs["enabled"])

    def test_fast_mode_still_runs_the_screener(self):
        with tempfile.TemporaryDirectory() as directory:
            roe_rs = self._config(directory, "fast")
            self.assertTrue(roe_rs["enabled"])

    def test_full_mode_still_runs_the_screener(self):
        with tempfile.TemporaryDirectory() as directory:
            roe_rs = self._config(directory, "full")
            self.assertTrue(roe_rs["enabled"])


if __name__ == "__main__":
    unittest.main()
