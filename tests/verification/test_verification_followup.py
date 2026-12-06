"""A refused completion asks for more evidence; the Orchestrator admits it, and nothing reaches the target except
through the normal Worker path. Coordinator, TaskStore and the real VerificationAgent; planner and Worker are scripted."""
import json
import tempfile
import unittest
from pathlib import Path

from tempera.agent.coordination import IntentRequest, PlanResult, TaskCoordinator, WorkerResult
from tempera.agents.verification import ExtraVerificationRequest, VerificationAgent
from tempera.db.tasks import TaskStore

URL = "http://t.test/admin"


def read(method="GET", url=URL):
    body = {"kind": "http_get", "url": url, "purpose": "read"}
    if method != "GET":
        body["method"] = method
    return json.dumps(body, sort_keys=True)


def observation(intent_id, status, method="GET"):
    return {"observation_id": f"o-{intent_id}-{method}", "intent_id": intent_id, "tool": "scoped_http_get",
            "target": URL, "status_code": status, "observation_status": "observed", "outcome": "success",
            "evidence_sha256": f"{status:x}".rjust(64, "0")}


class Agent(unittest.TestCase):
    def verify(self, intent, observations, **kw):
        return VerificationAgent().verify_intent(intent, observations, worker_done=True,
                                                 worker_produced_output=True, stored_action=True, **kw)

    def intent(self, **kw):
        return {"id": 1, "intent_id": "a", "required_evidence": ["http_observation"],
                "completion_conditions": ["status_code:200"], "text": read("HEAD"), **kw}

    def test_head_refused_by_the_server_asks_for_one_get_not_a_blind_retry(self):
        report = self.verify(self.intent(), [observation(1, 405)])
        self.assertEqual((report.verdict, report.reason), ("refused", "completion_conditions_not_met"))
        self.assertEqual([(r.kind, r.method, r.url) for r in report.request_more], [("http_get", "GET", URL)])
        self.assertEqual(report.missing_evidence, ("completion_condition:status_code:200",))

    def test_missing_evidence_with_no_new_action_to_try_asks_strategy_to_replan(self):
        report = self.verify(self.intent(text=read("GET")), [])
        self.assertEqual(report.reason, "no_observation_for_this_intent")
        self.assertEqual([r.kind for r in report.request_more], ["replan"])
        self.assertTrue(any("never repeated" in limit for limit in report.verification_limits))

    def test_deterministic_pass_makes_no_model_call(self):
        class Boom:
            def generate(self, **_):
                raise AssertionError("a model was called")
        report = VerificationAgent(provider=Boom(), semantic_conditions=True).verify_intent(
            self.intent(text=read("GET")), [observation(1, 200)], worker_done=True,
            worker_produced_output=True, stored_action=True)
        self.assertEqual((report.verdict, report.evidence_refs), ("verified", (f"{200:x}".rjust(64, "0"),)))


class Loop(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = TaskStore(Path(self.temp.name) / "tasks.sqlite3")
        self.task_id = self.store.create("t", "g")
        self.store.admit(self.task_id, ready=True)
        self.store.bootstrap(self.task_id, goals=["g"])
        self.agent = VerificationAgent()
        self.observations, self.planner_states, self.ran = [], [], []

    def run_loop(self, admit=True):
        def planner(state):
            self.planner_states.append(state)
            if not state["intents"]:
                return PlanResult(intents=(IntentRequest(read("HEAD"), intent_id="a", required_evidence=("http_observation",),
                                                         completion_conditions=("status_code:200",)),))
            return PlanResult()

        def worker(state, intent, context):
            method = json.loads(intent["text"]).get("method", "GET")
            self.ran.append((intent["intent_id"], method))
            self.observations.append(observation(intent["id"], 405 if method == "HEAD" else 200))
            return WorkerResult(facts=(f"observed {method}",))

        def verify(state, intent, result):
            return self.agent.verify_intent(intent, list(self.observations), worker_done=True,
                                            worker_produced_output=True, stored_action=True)

        def admitter(state, intent, report):
            return tuple(IntentRequest(read(r.method, r.url), intent_id=f"{intent['intent_id']}-verify",
                                       completion_conditions=tuple(intent["completion_conditions"]),
                                       required_evidence=tuple(intent["required_evidence"]))
                         for r in report.request_more if r.kind == "http_get")
        coordinator = TaskCoordinator(self.store, planner, worker, intent_completion_verifier=verify,
                                      followup_admitter=admitter if admit else None)
        status = coordinator.run(self.task_id, max_steps=20)
        return coordinator, status

    def test_extra_verification_is_admitted_runs_through_a_worker_and_the_refusal_reaches_strategy(self):
        coordinator, _ = self.run_loop()
        self.assertEqual(self.ran, [("a", "HEAD"), ("a-verify", "GET")])
        states = {i["intent_id"]: i for i in self.store.show(self.task_id)["intents"]}
        self.assertEqual((states["a"]["state"], states["a-verify"]["state"]), ("blocked", "done"))
        self.assertEqual(coordinator.followup_log[0]["admitted"], [states["a-verify"]["id"]])
        seen = [s for s in self.planner_states if s.get("verification_feedback")]
        self.assertTrue(seen and seen[0]["verification_feedback"][0]["missing_evidence"])

    def test_follow_up_is_limited_to_one_per_intent_and_needs_a_worker_like_any_intent(self):
        self.run_loop()
        source = next(i for i in self.store.show(self.task_id)["intents"] if i["intent_id"] == "a")
        again = self.store.add_verification_followups(
            self.task_id, source["id"], [IntentRequest(read("GET", URL + "?x=1"), intent_id="a-verify-2")])
        self.assertEqual(again, [])

    def test_without_an_admitter_nothing_new_is_scheduled(self):
        coordinator, _ = self.run_loop(admit=False)
        self.assertEqual(self.ran, [("a", "HEAD")])
        self.assertEqual(coordinator.followup_log[0]["admitted"], [])

    def test_request_objects_authorise_nothing(self):
        request = ExtraVerificationRequest("http_get", "why", URL)
        self.assertFalse(hasattr(request, "execute"))


if __name__ == "__main__":
    unittest.main()
