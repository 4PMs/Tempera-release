"""Verification feedback survives a restart; a decided semantic verdict is never re-requested; finding semantic
verification runs only in shadow, behind the evidence gates, and never changes a Finding's stored status."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from tempera.agent.coordination import IntentRequest, PlanResult, TaskCoordinator, WorkerResult
from tempera.agents.verification import VerificationAgent
from tempera.db.tasks import TaskStore
from tests.agent.test_planner_intent_contracts import PlannerContracts, Scripted, get
from tests.verification.test_verification_followup import observation, read


class Persistence(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "tasks.sqlite3"
        self.store = TaskStore(self.path)
        self.task_id = self.store.create("t", "g")
        self.store.admit(self.task_id, ready=True)
        self.store.bootstrap(self.task_id, goals=["g"])

    def refuse_once(self):
        observations = []

        def planner(state):
            if not state["intents"]:
                return PlanResult(intents=(IntentRequest(read("GET"), intent_id="a",
                                                         completion_conditions=("status_code:404",)),))
            return PlanResult()

        def worker(state, intent, context):
            observations.append(observation(intent["id"], 200))
            return WorkerResult(facts=("seen",))

        agent = VerificationAgent()
        TaskCoordinator(self.store, planner, worker, intent_completion_verifier=lambda s, i, r: agent.verify_intent(
            i, observations, worker_done=True, worker_produced_output=True, stored_action=True)).run(
            self.task_id, max_steps=10)

    def test_feedback_is_in_the_task_database_and_survives_a_new_process(self):
        self.refuse_once()
        reopened = TaskStore(self.path).show(self.task_id)          # a fresh object, as after stop and resume
        feedback = reopened["verification_feedback"]
        self.assertEqual(len(feedback), 1)
        self.assertEqual(feedback[0]["verdict"], "refused")
        self.assertIn("completion_condition:status_code:404", feedback[0]["missing_evidence"])

    def test_feedback_stops_being_shown_once_the_intent_is_no_longer_refused(self):
        self.refuse_once()
        node = TaskStore(self.path).show(self.task_id)["intents"][-1]["id"]
        self.store.reopen_intent(self.task_id, node)
        self.assertEqual(self.store.show(self.task_id)["verification_feedback"], [])

    def test_a_decided_semantic_verdict_is_reused_and_an_uncertain_one_is_not(self):
        class Counting:
            calls = 0

            def generate(self, **_):
                Counting.calls += 1
                return SimpleNamespace(content=json.dumps({"verdict": "satisfied", "reason": "ok", "missing": []}),
                                       usage={})
        agent = VerificationAgent(provider=Counting(), semantic_conditions=True)
        intent = {"id": 1, "intent_id": "a", "required_evidence": ["http_observation"],
                  "completion_conditions": ["page looks right"], "text": read("GET")}
        node = self.store.show(self.task_id)

        class Cache:
            def __init__(self, store, task_id):
                self.store, self.task_id = store, task_id

            def get(self, basis):
                return self.store.get_semantic_verdict(self.task_id, 1, basis)

            def put(self, basis, verdict):
                self.store.put_semantic_verdict(self.task_id, 1, basis, verdict)
        del node
        observations = [observation(1, 200)]
        for _ in range(3):
            agent.verify_intent(intent, observations, worker_done=True, worker_produced_output=True,
                                stored_action=True, semantic_cache=Cache(TaskStore(self.path), self.task_id))
        self.assertEqual(Counting.calls, 1)
        agent.verify_intent(intent, [observation(1, 200), {**observation(1, 301), "observation_id": "o2"}],
                            worker_done=True, worker_produced_output=True, stored_action=True,
                            semantic_cache=Cache(self.store, self.task_id))
        self.assertEqual(Counting.calls, 2)                           # different evidence: a new judgement


class _Quiet(PlannerContracts):
    for _name in [n for n in dir(PlannerContracts) if n.startswith("test_")]:
        locals()[_name] = None
    del _name


class Reporter(Scripted):
    """Scripted planner: observe /metrics, then report a finding that cites what was observed."""

    claim = True

    def __init__(self, base):
        super().__init__([[get(base, "/metrics", intent_id="m")]])
        self.reported = False
        self.semantic_calls = 0

    def generate(self, system_prompt, user_prompt, max_tokens=None, tools=None, **kw):
        from tempera.agent.provider import PlannerToolCall
        if "semantic" in system_prompt.lower() or "supports" in system_prompt.lower():
            self.semantic_calls += 1
        context = json.loads(user_prompt) if user_prompt.startswith("{") else {}
        facts = [f for f in context.get("facts", ()) if f.get("source_intent_ids") and "metrics" in f["summary"]]
        if facts and not self.reported and any(t.get("function", {}).get("name") == "report_finding" for t in tools or ()):
            self.reported = True
            fact = facts[0]
            call = PlannerToolCall("report_finding", {
                "intent_id": fact["source_intent_ids"][0], "fact_ids": [fact["id"]], "name": "Metrics exposed",
                "severity": "low", "summary": "The metrics page answered 200 without authentication.",
                **({"claim_type": "http_status", "claim_parameters": {"status_code": "200"}} if self.claim else {})}, "f1")
            return SimpleNamespace(provider="scripted", model=self.model, content="{}", tool_calls=(call,),
                                   finish_reason="stop", raw_response=None, usage={"prompt_tokens": 5, "completion_tokens": 1})
        return super().generate(system_prompt, user_prompt, max_tokens=max_tokens, tools=tools, **kw)


class FindingSemanticShadow(_Quiet):
    def test_shadow_with_semantic_stage_never_changes_the_finding_and_respects_the_evidence_gates(self):
        holder = {}

        def model(base):
            holder["p"] = Reporter(base)
            return holder["p"]
        result = self.scenario(None, extra={"verification": {"mode": "shadow", "finding_semantic": True}}, model=model)
        self.assertNotIn("crash", result, result.get("crash"))
        self.assertEqual([f["status"] for f in result["findings"]], ["confirmed"])   # unchanged by verification
        shadow = result["verification_shadow"]
        self.assertEqual(shadow["mode"], "shadow")
        self.assertEqual(shadow["metrics"]["total"], 1)
        # Without independent Gateway evidence the trust gate is not met, so no model is asked to rescue the claim.
        self.assertEqual(shadow["metrics"]["llm_calls"], 0)
        self.assertEqual(holder["p"].semantic_calls, 0)
        self.assertEqual(shadow["results"][0]["legacy_status"], "confirmed")
        self.assertNotEqual(shadow["results"][0]["verdict"]["verdict"], None)


if __name__ == "__main__":
    unittest.main()
