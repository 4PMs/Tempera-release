import tempfile
import unittest
from pathlib import Path


class ReadQueryValueVariantsEnabled(unittest.TestCase):
    """A Console-launched run is always read-only (scope.destructive_actions is always False in
    LocalOrchestrator._build_config). Distinct payload values probed in the same GET/HEAD query
    parameter (e.g. trying several XSS/SQLi payloads one at a time) are different security tests,
    not retries of the same action - but with allow_read_query_value_variants left at its False
    default, every probe after the first one hashes to the same action_key and is denied as
    duplicate_action with no evidence captured, producing a false negative rather than a safety
    decision. See tests/artifacts/external-owasp-benchmarkjava-20261203/raw-p8/BenchmarkTest00724
    for a live Run where this happened (TP in p6, flipped to FN in p8)."""

    def test_assessment_run_enables_value_sensitive_read_dedup(self):
        from apps.console.backend.runs.local_orchestrator import LocalOrchestrator

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            orchestrator = LocalOrchestrator(root / "runs", root / "keys")
            saved, _ = orchestrator._build_config(root / "run", {
                "model": "deepseek-chat", "provider": "deepseek", "provider_api_key": "abcdefgh",
                "target_url": "http://127.0.0.1:8000", "run_profile": "assessment",
                "roe_rs_masking_mode": "fast", "roe_tier": "basic",
            })
            self.assertTrue(saved["_config"]["scope"]["allow_read_query_value_variants"])
            self.assertFalse(saved["_config"]["scope"]["destructive_actions"])


if __name__ == "__main__":
    unittest.main()
