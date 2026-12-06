"""Intent completion inside a real run (scripted model, local throw-away target), plus the rules that are not covered by
tests/agent/test_intent_completion.py. The in-run cases read what the TaskStore and the run result actually hold."""
import json
import unittest

from tempera.intents.completion import judge_completion
from tests.agent.test_planner_intent_contracts import PlannerContracts, get


def intent(**kw):
    return {"id": 1, "intent_id": "a", "required_evidence": ["http_observation"], "completion_conditions": [],
            "text": json.dumps({"kind": "http_get", "url": "http://t.test/m", "purpose": "p"}), **kw}


def obs(**kw):
    return {"observation_id": "o1", "intent_id": 1, "tool": "scoped_http_get", "target": "http://t.test/m",
            "status_code": 200, "observation_status": "observed", "outcome": "observed", "evidence_sha256": "a" * 64, **kw}


def judge(i, observations, **kw):
    args = dict(worker_done=True, worker_produced_output=True, stored_action=True)
    args.update(kw)
    return judge_completion(i, observations, **args)


class Rules(unittest.TestCase):
    def test_own_observation_completes_and_records_basis(self):
        j = judge(intent(), [obs()])
        self.assertEqual((j.complete, j.trust, j.evidence_observation_ids), (True, "observed", ("o1",)))

    def test_workers_own_claim_without_output_is_not_completion_and_keeps_the_observation(self):
        j = judge(intent(), [obs()], worker_produced_output=False)
        self.assertEqual((j.complete, j.reason, j.partial_observation_ids), (False, "worker_claim_without_output", ("o1",)))

    def test_blocked_or_errored_observation_is_not_evidence(self):
        for outcome in ("policy_blocked", "policy_restricted", "execution_error"):
            self.assertFalse(judge(intent(), [obs(outcome=outcome)]).complete, outcome)
        self.assertFalse(judge(intent(), [obs(observation_status="unknown")]).complete)

    def test_status_condition_must_be_met_by_the_observation(self):
        i = intent(completion_conditions=["status_code:404"])
        j = judge(i, [obs(status_code=200)])
        self.assertEqual((j.complete, j.reason), (False, "completion_conditions_not_met"))
        self.assertTrue(judge(i, [obs(status_code=404)]).complete)

    def test_unknown_evidence_kind_fails_closed(self):
        self.assertFalse(judge(intent(required_evidence=["screenshot"]), [obs()]).complete)

    def test_free_text_condition_is_recorded_as_not_machine_checked(self):
        j = judge(intent(completion_conditions=["the page looks complete"]), [obs()])
        self.assertTrue(j.complete)
        self.assertEqual(j.unjudged_conditions, ("the page looks complete",))
        self.assertIn("not machine-checked", j.basis)


class InARun(PlannerContracts):
    # Only the tests defined here are meant to run; the inherited planner tests live in their own module.
    for _name in [n for n in dir(PlannerContracts) if n.startswith("test_")]:
        locals()[_name] = None
    del _name

    def test_unmet_condition_blocks_the_intent_keeps_the_observation_and_holds_the_successor(self):
        r = self.scenario(lambda b: [[
            get(b, "/metrics", intent_id="first", completion_conditions=["status_code:404"]),
            get(b, "/fixtures/probe", intent_id="second", depends_on=["first"])]])
        states = {i["intent_id"]: i for i in r["intents"] if i.get("intent_id") in ("first", "second")}
        self.assertEqual(states["first"]["state"], "blocked")
        self.assertEqual(states["first"]["status_reason"], "completion_conditions_not_met")
        self.assertNotEqual(states["second"]["state"], "done")
        self.assertFalse([a for a in r["actions"] if "/fixtures/probe" in str(a)])   # successor never ran
        kept = [o for o in r["worker_observations"] if str(o.get("target", "")).endswith("/metrics")]
        self.assertTrue(kept and kept[0]["observation_status"] == "observed")        # partial observation preserved
        judged = [j for j in r["completion_judgements"] if j["intent_id"] == "first"]
        self.assertFalse(judged[0]["complete"])
        self.assertEqual(list(judged[0]["partial_observation_ids"]), [kept[0]["observation_id"]])

    def test_met_condition_completes_and_activates_the_successor(self):
        r = self.scenario(lambda b: [[
            get(b, "/metrics", intent_id="first", completion_conditions=["status_code:200"]),
            get(b, "/fixtures/probe", intent_id="second", depends_on=["first"])]])
        states = {i["intent_id"]: i["state"] for i in r["intents"] if i.get("intent_id") in ("first", "second")}
        self.assertEqual(states, {"first": "done", "second": "done"})
        first = next(j for j in r["completion_judgements"] if j["intent_id"] == "first")
        self.assertEqual(first["trust"], "observed")


if __name__ == "__main__":
    unittest.main()
