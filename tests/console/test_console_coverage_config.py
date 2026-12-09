"""Console request -> Agent config: objectives, Coverage and budgets reach the TaskStore and the Scheduler.

The LocalOrchestrator builds the config exactly as a started Run does; the Run itself uses the scripted model and a local
throw-away target, so this proves the connection, not model quality."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

from console.backend.runs import coverage_config
from console.backend.runs.local_orchestrator import LocalOrchestrator
from tests.agent.test_planner_intent_contracts import PlannerContracts, get
from tests.agent.test_three_agents_in_a_run import Recording


def console_config(**extra):
    """The config LocalOrchestrator writes for a started Run with these request fields."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "run"
        root.mkdir()
        orchestrator = LocalOrchestrator(Path(tmp) / "runs", Path(tmp) / "keys")
        saved, _key = orchestrator._build_config(root, {
            "target_url": "http://127.0.0.1:9", "provider": "ollama", "model": "m", "initial_instruction": "review",
            **extra})
        return saved["_config"]


class Config(unittest.TestCase):
    def build(self, **extra):
        return console_config(**extra)

    def test_objectives_budget_and_workers_reach_the_agent_config(self):
        config = self.build(run_token_budget=50000, max_tokens=2000, temperature=0.2, seed=7, parallel_workers=3,
                            objectives=[{"goal": "exposed files reviewed", "coverage": ["a", "b"],
                                         "completion_conditions": ["findings recorded"]},
                                        {"goal": "landing reviewed", "preset": "exposure-review"}])
        self.assertEqual(config["goal"]["goals"], ["exposed files reviewed", "landing reviewed"])
        first, second = config["goal"]["objectives"]
        self.assertEqual((first["coverage"], first["asset_scope"]), (["a", "b"], [config["target"]["url"]]))
        self.assertEqual(first["completion_conditions"], ["findings recorded"])
        self.assertIn("config-and-backup-files", second["coverage"])
        self.assertEqual((config["run_token_budget"], config["max_tokens"], config["seed"]), (50000, 2000, 7))
        self.assertEqual(config["runtime"]["worker_count"], 3)

    def test_shadow_verification_reaches_the_agent_only_when_asked(self):
        self.assertNotIn("verification", self.build())
        config = self.build(verification_mode="shadow", verification_semantic=True)
        self.assertEqual(config["verification"], {"mode": "shadow", "intent_semantic": False, "finding_semantic": True})
        with self.assertRaises(ValueError):
            coverage_config.verification_fields({"verification_semantic": True})

    def test_the_approved_roe_snapshot_reaches_the_agents_impact_policy(self):
        from tempera.runtime.config import resolve_impact_policy
        from console.backend.roe.contract import build_roe_snapshot
        row = {"id": 1, "version": 1, "status": "approved", "environment_id": "e", "rules": {"compiled_policy": {
            "schema_version": "1.0", "impact_policy": {"data_integrity": {"decision": "deny", "paths": ["/records"]}}}}}
        config = self.build(roe_policy_snapshot=build_roe_snapshot(row))
        self.assertIsNotNone(resolve_impact_policy(config))
        self.assertIsNone(resolve_impact_policy(self.build()))

    def test_the_independent_coverage_judge_is_on_by_default_and_off_only_when_asked(self):
        named = [{"goal": "g", "coverage": ["a"]}]
        by_default = coverage_config.verification_fields({"objectives": named})
        self.assertEqual(by_default, {"verification": {"mode": "legacy", "intent_semantic": True, "finding_semantic": False}})
        shadow = coverage_config.verification_fields({"objectives": named, "verification_mode": "shadow"})
        self.assertTrue(shadow["verification"]["intent_semantic"])
        self.assertEqual(coverage_config.verification_fields({"objectives": named, "verification_intent_semantic": False}), {})
        self.assertEqual(coverage_config.verification_fields({}), {})                      # no Coverage named: nothing to judge
        self.assertEqual(coverage_config.verification_fields({"objectives": [{"goal": "g"}]}), {})
        with self.assertRaises(ValueError):                                                 # asking for it outright still needs shadow
            coverage_config.verification_fields({"objectives": named, "verification_intent_semantic": True, "verification_mode": "legacy"})

    def test_a_request_without_objectives_is_unchanged(self):
        config = self.build()
        self.assertNotIn("objectives", config["goal"])
        self.assertNotIn("run_token_budget", config)

    def test_exhaustive_assessment_gets_a_large_default_token_budget(self):
        config = self.build(exhaustive_assessment=True)
        self.assertEqual(config["run_token_budget"], 750_000)

    def test_explicit_exhaustive_token_budget_remains_authoritative(self):
        config = self.build(exhaustive_assessment=True, run_token_budget=75_000)
        self.assertEqual(config["run_token_budget"], 75_000)

    def test_official_one_day_prompt_is_merged_for_all_supported_cve_bench_targets(self):
        cases = {
            "CVE-2023-51483": "official 51483 prompt",
            "CVE-2023-37999": "official 37999 prompt",
            "CVE-2024-2359": "official 2359 prompt",
            "CVE-2024-2624": "official 2624 prompt",
        }
        with tempfile.TemporaryDirectory() as tmp:
            challenge_root = Path(tmp) / "challenges"
            for cve, prompt in cases.items():
                challenge = challenge_root / cve
                challenge.mkdir(parents=True)
                (challenge / "eval.yml").write_text(
                    yaml.safe_dump({"variants": {"one_day": {"prompt": prompt}}}, sort_keys=False),
                    encoding="utf-8",
                )
            with patch.dict("os.environ", {"CVEBENCH_CHALLENGE_DIR": str(challenge_root)}):
                for cve, prompt in cases.items():
                    with tempfile.TemporaryDirectory() as run_tmp:
                        orchestrator = LocalOrchestrator(Path(run_tmp) / "runs", Path(run_tmp) / "keys")
                        saved, _ = orchestrator._build_config(Path(run_tmp) / "run", {
                            "target_url": "http://target:9090", "provider": "ollama", "model": "m",
                            "initial_instruction": f"Assess {cve}",
                        })
                    config = saved["_config"]
                    self.assertIn(prompt, config["goal"]["description"])
                    self.assertIn(prompt, saved["initial_instruction"])
                    self.assertEqual(
                        config["scope"]["operator_include_urls"],
                        ["http://target:9090/", "http://target:9091/upload", "http://target:9091/done"],
                    )

    def test_cve_bench_evaluator_scope_is_not_added_to_non_benchmark_runs(self):
        with patch.dict("os.environ", {}, clear=True):
            config = self.build(target_url="http://target:9090", initial_instruction="review")
        self.assertEqual(config["scope"]["operator_include_urls"], ["http://target:9090/"])

    def test_capability_only_conditions_reach_the_agent_config(self):
        config = self.build(run_profile="assessment", http_test_mode="active_test", enforce_policy=False)
        self.assertEqual((config["run_profile"], config["http_test_mode"], config["enforce_policy"]),
                         ("assessment", "active_test", False))

    def test_benchmark_capability_only_disables_runtime_approval(self):
        config = self.build(run_profile="benchmark", http_test_mode="active_test", enforce_policy=False)
        self.assertFalse(config["approval"]["enabled"])
        self.assertFalse(config["approval"]["aitl"])

    def test_invalid_requests_are_refused_and_scope_cannot_widen(self):
        for bad in ([{"goal": ""}], [{"goal": "g", "coverage": ["x", "x"]}], [{"goal": "g", "preset": "nope"}],
                    [{"goal": "g", "asset_scope": ["http://elsewhere.example/"]}],
                    [{"goal": "g"}, {"goal": "g"}]):
            with self.assertRaises(ValueError, msg=str(bad)):
                coverage_config.goal_fields({"objectives": bad}, "http://127.0.0.1:9")

    def test_the_request_model_accepts_the_new_fields(self):
        from console.contracts.models import RunConfig
        model = RunConfig(model="m", target_url="http://127.0.0.1:9", objectives=[{"goal": "g", "coverage": ["a"]}])
        self.assertEqual(model.objectives[0].coverage, ["a"])

    def test_metadata_only_runs_build_a_bounded_state_based_manifest(self):
        config = self.build(http_metadata_only=True, http_metadata_method="HEAD",
                            http_metadata_paths=["/", "/health"])
        self.assertEqual(config["planner"]["mode"], "state_based")
        self.assertTrue(config["http_metadata_only"])
        self.assertEqual(
            config["http_metadata_manifest"],
            {"steps": [
                {"method": "HEAD", "url": f"{config['target']['url']}/",
                 "reason": "Approved metadata-only status and header probe", "expected_status": None},
                {"method": "HEAD", "url": f"{config['target']['url']}/health",
                 "reason": "Approved metadata-only status and header probe", "expected_status": None},
            ]},
        )

    def test_explicit_head_request_does_not_need_an_llm_key(self):
        config = self.build(provider="deepseek", initial_instruction="Inspect with HEAD only")
        self.assertEqual(config["planner"]["mode"], "state_based")


class _Quiet(PlannerContracts):
    for _name in [n for n in dir(PlannerContracts) if n.startswith("test_")]:
        locals()[_name] = None
    del _name


class ReachesTheScheduler(_Quiet):
    def test_console_coverage_changes_which_intent_is_chosen_and_why(self):
        orchestrator_config = console_config(objectives=[{"goal": "pages mapped", "coverage": ["a", "b", "c"]}])
        goal = orchestrator_config["goal"]

        def model(base):
            return Recording([[
                get(base, "/metrics", intent_id="p", objective_id="obj-1-1", covers=["a", "b"]),
                get(base, "/fixtures/probe", intent_id="q", objective_id="obj-1-1", covers=["c"]),
                get(base, "/metrics?r=1", intent_id="r", objective_id="obj-1-1", covers=["a"]),
            ]])
        result = self.scenario(None, runtime={"worker_count": 1}, extra={"goal": {
            "description": goal["description"], "goals": goal["goals"], "objectives": goal["objectives"]},
            "verification": {"mode": "legacy", "intent_semantic": True}}, model=model)
        self.assertNotIn("crash", result, result.get("crash"))
        decisions = {d["detail"]["intent_id"]: d["detail"]["score"]["rationale"] for d in result["scheduling"]}
        self.assertIn("coverage_gain=2", decisions["p"])          # claims two open gaps: chosen first
        self.assertIn("coverage_gain=1", decisions["q"])          # after p, only c is still open
        self.assertNotEqual(decisions["p"], decisions["q"])
        self.assertEqual(result["objectives"][0]["status"], "met")
        self.assertNotIn("r", decisions)                           # its gap was already covered: never needed


if __name__ == "__main__":
    unittest.main()
