import tempfile
import unittest
from pathlib import Path

from apps.console.contracts.models import RunConfig
from tempera.roe_rs.response_filter import (
    RoeRsResponseFilter,
    build_response_filter,
    parse_filter_settings,
)


ROE = "# Response ROE\n\n## Forbidden\n- credentials\n"


class MaskingModes(unittest.TestCase):
    def test_full_is_the_existing_default(self):
        settings = parse_filter_settings({"enabled": True, "roe_path": "roe.md", "base_url": "http://127.0.0.1:11434"})
        self.assertEqual(settings.masking_mode, "full")

    def test_fast_never_constructs_a_model_client_and_keeps_rule_masking(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "roe.md").write_text(ROE, encoding="utf-8")
            response_filter = build_response_filter(
                {"enabled": True, "roe_path": "roe.md", "base_url": "http://127.0.0.1:1", "masking_mode": "fast"},
                base_dir=root,
            )
            self.assertIsNone(response_filter.model_client)
            result = response_filter.filter(
                b'{"DB_PASSWORD":"hunter2","status":"ok"}',
                "application/json",
                truncated=False,
            )
            self.assertNotIn(b"hunter2", result)
            self.assertIn(b"[REDACTED:secret]", result)

    def test_fast_text_path_does_not_call_a_screener(self):
        response_filter = RoeRsResponseFilter(ROE, None, masking_mode="fast")
        result = response_filter.filter_text("API_TOKEN=hunter2\nstatus=ok", source="http_body")
        self.assertNotIn("hunter2", result)
        self.assertIn("status=ok", result)

    def test_invalid_mode_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_filter_settings({"enabled": True, "roe_path": "roe.md", "masking_mode": "unsafe"})

    def test_benchmark_requires_profile_and_explicit_approval(self):
        base = {"model": "m", "target_url": "http://127.0.0.1:8000"}
        with self.assertRaises(ValueError):
            RunConfig(**base, roe_rs_masking_mode="benchmark")
        config = RunConfig(**base, run_profile="benchmark", roe_rs_masking_mode="benchmark", roe_rs_benchmark_approved=True)
        self.assertEqual(config.roe_rs_masking_mode, "benchmark")

    def test_fast_is_not_allowed_for_strict_roe(self):
        with self.assertRaises(ValueError):
            RunConfig(model="m", target_url="http://127.0.0.1:8000", roe_tier="strict", roe_rs_masking_mode="fast")

    def test_selected_mode_reaches_agent_config(self):
        from apps.console.backend.runs.local_orchestrator import LocalOrchestrator

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            orchestrator = LocalOrchestrator(root / "runs", root / "keys")
            saved, _ = orchestrator._build_config(root / "run", {
                "model": "deepseek-chat", "provider": "deepseek", "provider_api_key": "abcdefgh",
                "target_url": "http://127.0.0.1:8000", "run_profile": "assessment",
                "roe_rs_masking_mode": "fast", "roe_tier": "basic",
            })
            self.assertEqual(saved["_config"]["roe_rs"]["masking_mode"], "fast")


if __name__ == "__main__":
    unittest.main()
