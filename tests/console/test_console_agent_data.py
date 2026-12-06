"""The Console's orchestration view carries the per-role, ledger, scheduler, resource, verification, progress and
termination data of a real (scripted-model) run, read back from the files the run wrote."""
import shutil
import tempfile
import unittest
from pathlib import Path

from console.backend.runs import orchestration_view
from tests.agent.test_planner_intent_contracts import get
from tests.agent.test_three_agents_in_a_run import GOAL, Recording, ThreeAgents


class ViewData(ThreeAgents):
    def view_of(self, result):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name) / "RUNS" / "r1"
        (root / "agent" / "runs").mkdir(parents=True)
        shutil.copytree(result["run_dir"], root / "agent" / "runs" / Path(result["run_dir"]).name)
        return orchestration_view.build(root)

    def test_goal_completed_run_shows_roles_ledger_scheduler_and_verification(self):
        result, _ = self._objective_run(("metrics", "probe"))
        view = self.view_of(result)
        self.assertEqual(view["termination"]["outcome"], "goal_completed")
        self.assertEqual(view["agents"]["pentest"]["component"], "PentestAgent")
        self.assertEqual(view["agents"]["orchestrator"]["model"], False)
        self.assertGreaterEqual(view["agents"]["strategy"]["calls"], 1)
        objective = view["objectives"][0]
        self.assertEqual((objective["status"], objective["gaps"]), ("met", []))
        self.assertTrue(all(c["state"] == "covered" and c["evidence_refs"] for c in objective["coverage"]))
        self.assertTrue(view["scheduling"] and all(d["rationale"] for d in view["scheduling"]))
        judged = view["verification"]["judgements"]
        self.assertTrue(judged and all(j["verdict"] == "verified" for j in judged))
        self.assertEqual(view["resources"], {"leases": [], "waiting": []})
        self.assertEqual(view["progress"]["events"], [])
        self.assertIn("by_role", view["model_usage"])

    def test_partial_complete_is_not_reported_as_goal_completed(self):
        def make(base):
            return Recording([[get(base, "/metrics", intent_id="first", objective_id="obj-1-1", covers=["metrics"])]] + [
                [get(base, f"/metrics?n={n}", intent_id=f"again-{n}")] for n in range(1, 13)])
        result = self.scenario(None, runtime={"stall_rounds": 2, "max_steps": 200}, extra={"goal": GOAL}, model=make)
        view = self.view_of(result)
        self.assertEqual((view["termination"]["reason"], view["termination"]["outcome"]),
                         ("partial_complete", "partial_complete"))
        self.assertFalse(view["termination"]["goal_met"])
        self.assertEqual([e["event"] for e in view["progress"]["events"]], ["replan_requested", "stalled"])
        self.assertEqual(view["objectives"][0]["status"], "partially_covered")
        self.assertEqual(view["objectives"][0]["gaps"], ["probe"])

    def test_a_refusal_and_its_request_are_visible(self):
        def make(base):
            return Recording([[get(base, "/metrics", intent_id="m", objective_id="obj-1-1", covers=["metrics"],
                                   completion_conditions=["status_code:404"])]])
        view = self.view_of(self.scenario(None, extra={"goal": GOAL}, model=make))
        refused = next(j for j in view["verification"]["judgements"] if j["intent_ref"] == "m")
        self.assertEqual(refused["verdict"], "refused")
        self.assertIn("completion_condition:status_code:404", refused["missing_evidence"])
        self.assertTrue(refused["request_more"])
        self.assertTrue(view["verification"]["feedback"])


if __name__ == "__main__":
    unittest.main()
