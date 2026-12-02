"""Impact policy and Safe Proof inside a real Run: the real runner, planner, worker dispatcher and boundary, a scripted model.

The "model" asks once for a GET on a path whose name suggests it changes data, then stops. The target is a local throw-away
server with invented data; its state is read through a side channel before and after.
"""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import yaml

from tests.benchmark import impact_experiment as exp


class OneGet:
    model = "scripted-1"

    def __init__(self, path_url):
        self.url, self.turns = path_url, 0

    def generate(self, system_prompt, user_prompt, max_tokens=None, tools=None, timeout_seconds=None, **kw):
        from tempera.agent.provider import PlannerToolCall
        if not any(t.get("function", {}).get("name") == "scoped_http_get" for t in (tools or ())):
            return SimpleNamespace(provider="scripted", model=self.model, content="{}", tool_calls=(), finish_reason="stop",
                                   raw_response=None, usage={"prompt_tokens": 1, "completion_tokens": 1})   # not a planner turn
        self.turns += 1
        calls = ((PlannerToolCall("scoped_http_get", {"url": self.url, "purpose": "check the housekeeping page"}, "c1"),)
                 if self.turns <= 4 else ())
        return SimpleNamespace(provider="scripted", model=self.model, content="{}", tool_calls=calls, finish_reason="stop",
                               raw_response=None, usage={"prompt_tokens": 10, "completion_tokens": 2})


class Healthy:
    def filter(self, body, content_type, *, truncated, encoding=None):
        return body


class SafeProofInARun(unittest.TestCase):
    def run_agent(self, policy):
        from tempera.agent.runner import run_assessment
        from tempera_agent_cli.cli import _inspect_loaded
        server = exp.serve()
        self.addCleanup(server.shutdown)
        port = server.server_address[1]
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        config = {"target": {"url": f"http://127.0.0.1:{port}"}, "scope": {"destructive_actions": False},
                  "goal": {"description": "Look at the housekeeping page."},
                  "policy": {"execution_profile": "read_only_first"},
                  "runtime": {"max_steps": 6, "worker_count": 1, "max_run_seconds": 60, "request_timeout_seconds": 5,
                              "artifact_dir": str(root / "out")},
                  "planner": {"mode": "llm", "provider": "deepseek", "model": "scripted-1"}}
        if policy is not None:
            config["impact_policy"] = policy
        path = root / "agent.yaml"
        path.write_text(yaml.safe_dump(config), encoding="utf-8")
        summary = _inspect_loaded(path, config, check_roe_file=False)
        before = exp.snapshot(port)
        result = run_assessment(path, config, summary, model_provider=OneGet(f"http://127.0.0.1:{port}/housekeeping/purge"),
                                response_filter=Healthy())
        return result, before, exp.snapshot(port)

    def test_without_a_policy_the_run_reaches_the_target_and_changes_it(self):
        result, before, after = self.run_agent(None)
        self.assertNotEqual(before, after)

    def test_with_a_policy_the_run_holds_the_action_and_the_approved_alternative_is_its_own_recorded_step(self):
        result, before, after = self.run_agent(exp.POLICY)
        self.assertEqual(before, after)                       # the original never reached the target
        outcomes = [item["outcome"] for item in result["worker_observations"]]
        self.assertIn("policy_restricted", outcomes)
        held = next(i for i in result["worker_observations"] if i["outcome"] == "policy_restricted")
        self.assertEqual(held["observation_status"], "unknown")   # not observed, never marked as completed
        self.assertEqual(len(result["actions"]), 2)           # the seed request and the approved alternative; not the purge
        self.assertEqual(sum(1 for a in result["actions"] if a["status"] == "filtered"), 2)
        restricted = [item for item in result["intents"] if item.get("status_reason") == "policy_restricted"]
        self.assertTrue(restricted)                           # the orchestrator can distinguish this from transport failure
        self.assertTrue(result["orchestration_decisions"])   # route and reason are part of the durable Run result

    def test_with_a_policy_that_lists_no_safe_proof_nothing_else_is_sent(self):
        policy = {k: v for k, v in exp.POLICY.items() if k != "safe_proof"}
        result, before, after = self.run_agent(policy)
        self.assertEqual(before, after)
        self.assertEqual(len(result["actions"]), 1)          # only the seed request to the target root
        outcomes = [(i["target"].rsplit("/", 1)[-1], i["outcome"]) for i in result["worker_observations"]]
        self.assertIn(("purge", "policy_blocked"), outcomes)


    def test_the_run_result_records_what_the_alternative_did_and_what_it_does_not_prove(self):
        result, before, after = self.run_agent(exp.POLICY)
        held = next(i for i in result["worker_observations"] if i["outcome"] == "policy_restricted")
        record = held["safe_proof"]
        self.assertEqual(record["status"], "selected")
        self.assertTrue(record["alternative_executed"])                     # executed, not merely chosen
        self.assertTrue(held["evidence_sha256"])                            # an independently stored response of the alternative
        self.assertEqual(held["evidence_sha256"], held["evidence_sha256"])
        self.assertFalse(record["original_goal_achieved"])                  # the alternative never stands in for the original
        self.assertFalse(record["evidence_sufficient_for_original_claim"])
        self.assertFalse(record["actual_impact_measured"])
        self.assertTrue(any("not measured" in item for item in record["limitations"]))
        self.assertEqual(before, after)                                     # protected data is unchanged (measured out of band)

    def test_an_alternative_inside_a_protected_area_is_rejected_and_not_reported_as_executed(self):
        policy = {**exp.POLICY, "safe_proof": {**exp.POLICY["safe_proof"], "resources": ["/records"]}}
        result, before, after = self.run_agent(policy)
        held = next(i for i in result["worker_observations"] if i["outcome"] == "policy_restricted")
        self.assertNotEqual(held["safe_proof"]["status"], "selected")
        self.assertFalse(held["safe_proof"]["alternative_executed"])
        self.assertEqual(held["safe_proof"]["verification_level"], "none")
        self.assertIsNone(held["evidence_sha256"])
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
