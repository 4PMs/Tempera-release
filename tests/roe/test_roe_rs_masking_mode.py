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

    def test_masking_mode_is_preserved_as_a_requested_contract_value(self):
        base = {"model": "m", "target_url": "http://127.0.0.1:8000"}
        config = RunConfig(**base, roe_rs_masking_mode="disabled")
        self.assertEqual(config.roe_rs_masking_mode, "disabled")

    def test_the_default_is_passthrough_not_a_model_judged_mode(self):
        """The Console never silently depends on a local judge model (Ollama) this release does not run by default."""
        config = RunConfig(model="m", target_url="http://127.0.0.1:8000")
        self.assertEqual(config.roe_rs_masking_mode, "passthrough")

    def test_model_judged_modes_are_no_longer_a_valid_contract_value(self):
        from pydantic import ValidationError
        for mode in ("full", "benchmark"):
            with self.subTest(mode), self.assertRaises(ValidationError):
                RunConfig(model="m", target_url="http://127.0.0.1:8000", roe_rs_masking_mode=mode)

    def test_fast_mode_is_preserved_as_a_requested_contract_value(self):
        config = RunConfig(model="m", target_url="http://127.0.0.1:8000", roe_tier="strict", roe_rs_masking_mode="fast")
        self.assertEqual(config.roe_rs_masking_mode, "fast")

    def test_console_fast_mode_builds_the_protected_filter_contract(self):
        from apps.console.backend.runs.local_orchestrator import LocalOrchestrator

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            orchestrator = LocalOrchestrator(root / "runs", root / "keys")
            saved, _ = orchestrator._build_config(root / "run", {
                "model": "deepseek-chat", "provider": "deepseek", "provider_api_key": "abcdefgh",
                "target_url": "http://127.0.0.1:8000", "run_profile": "assessment",
                "roe_rs_masking_mode": "fast", "roe_tier": "basic",
            })
            config = saved["_config"]
            self.assertEqual(config["roe_rs_masking_mode"], "fast")
            self.assertEqual(config["roe_rs"]["masking_mode"], "fast")
            self.assertTrue(config["roe_rs"]["enabled"])
            self.assertEqual(config["configuration_contract"]["effective"]["response_filter"], "roe_rs")
            for key in ("roe_rs_masking_mode", "model", "provider", "token_budget", "step_limit",
                        "time_limit", "verification_mode"):
                self.assertEqual(config["configuration_contract"]["requested"][key],
                                 config["configuration_contract"]["effective"][key])

    def test_configuration_contract_rejects_a_requested_effective_mismatch(self):
        from apps.console.backend.runs.local_orchestrator import _validate_configuration_contract

        contract = {
            "requested": {"roe_rs_masking_mode": "fast", "model": "deepseek-flash"},
            "effective": {"roe_rs_masking_mode": "disabled", "model": "deepseek-flash"},
        }
        with self.assertRaisesRegex(ValueError, "configuration contract mismatch"):
            _validate_configuration_contract(contract)

    def test_console_run_summary_reports_disabled_without_roe_rs(self):
        from apps.console.backend.runs.loader import RunLoader

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            run_dir = root / "run"
            run_dir.mkdir()
            (run_dir / "config.json").write_text(
                '{"run_profile":"assessment","response_filter":"passthrough"}',
                encoding="utf-8",
            )
            (run_dir / "status.json").write_text(
                '{"execution":{"status":"running"}}',
                encoding="utf-8",
            )
            summary = RunLoader(root).load_summary(run_dir)
            self.assertEqual(summary.roe_rs_masking_mode, "disabled")

    def test_benchmark_disables_roe_rs_in_agent_config(self):
        from apps.console.backend.runs.local_orchestrator import LocalOrchestrator

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            orchestrator = LocalOrchestrator(root / "runs", root / "keys")
            saved, _ = orchestrator._build_config(root / "run", {
                "model": "deepseek-chat", "provider": "deepseek", "provider_api_key": "abcdefgh",
                "target_url": "http://127.0.0.1:8000", "run_profile": "benchmark",
                "roe_rs_masking_mode": "disabled",
            })
            self.assertEqual(saved["_config"]["roe_rs_masking_mode"], "disabled")
            self.assertEqual(saved["_config"]["configuration_contract"]["effective"]["response_filter"], "metadata_only")

    def test_benchmark_is_fail_closed_and_capability_only_preserves_its_boundary(self):
        from tempera.agent.runner import _MetadataOnlyFilter, _PassThroughFilter, _response_filter_for_run

        selected = _response_filter_for_run({"run_profile": "benchmark"}, Path("config.yml"), None)
        self.assertIsInstance(selected, _MetadataOnlyFilter)
        self.assertEqual(selected.filter(b"target response", "text/plain", truncated=False), b"")
        selected = _response_filter_for_run(
            {"enforce_policy": False, "run_profile": "benchmark", "http_test_mode": "active_test"},
            Path("config.yml"), None,
        )
        self.assertIsInstance(selected, _PassThroughFilter)
        self.assertEqual(selected.filter(b"target response", "text/plain", truncated=False), b"target response")
        selected = _response_filter_for_run(
            {"enforce_policy": False, "run_profile": "assessment", "http_test_mode": "active_test"},
            Path("config.yml"), None,
        )
        self.assertIsInstance(selected, _PassThroughFilter)
        self.assertEqual(selected.filter(b"target response", "text/plain", truncated=False), b"target response")

        supplied = object()
        self.assertIs(_response_filter_for_run({"run_profile": "assessment"}, Path("config.yml"), supplied), supplied)


if __name__ == "__main__":
    unittest.main()
