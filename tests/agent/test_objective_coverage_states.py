"""Coverage is what was inspected, told apart from what was merely attempted, blocked or failed - and from what was found.

The 2026-12-02 evaluation had every Coverage Run "met" while none of the planted pages in scope had been read: an intent that only
re-read the stored index page declared it covered `status-and-metrics-pages`, and that was accepted.
"""
import json
import tempfile
import unittest
from pathlib import Path

from tempera.agent.coordination import IntentRequest
from tempera.db.tasks import TaskStore
from tempera.intents.completion import judge_completion

ITEMS = ["status-and-metrics-pages", "config-and-backup-files", "debug-and-log-output", "admin-data-exports"]


def http(url):
    return json.dumps({"kind": "http_get", "url": url, "purpose": "check"}, sort_keys=True)


def artifact(name):
    return json.dumps({"kind": "artifact_read", "name": name, "offset": 0}, sort_keys=True)


class CoverageStates(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = TaskStore(Path(self.temp.name) / "tasks.sqlite3")
        self.task_id = self.store.create("assessment", "assess")
        self.store.admit(self.task_id, ready=True)
        self.store.bootstrap(self.task_id, goals=["exposed data identified"],
                             objectives=[{"coverage": ITEMS, "asset_scope": ["https://t.example/"]}])
        self.objective = f"obj-{self.task_id}-1"

    def run_intent(self, intent_text, covers, *, state="done", facts=("seen",), **kwargs):
        self.store.apply_plan(self.task_id, observed_worker_revision=0, intents=(
            IntentRequest(intent_text, intent_id=f"i{len(self.store.show(self.task_id)['intents'])}", objective_id=self.objective,
                          covers=tuple(covers)),))
        claimed = self.store.claim_next(self.task_id, "w1")
        self.store.apply_worker_result(self.task_id, claimed["id"], "w1", state=state,
                                       facts=facts if state == "done" else (), evidence_refs=("a" * 64,), **kwargs)

    def states(self):
        objective = self.store.show(self.task_id)["objectives"][0]
        return {item["item"]: item["state"] for item in objective["coverage"]}, objective

    def test_re_reading_stored_data_is_attempted_not_covered_and_the_objective_is_not_met(self):
        self.run_intent(artifact("diagnostic-3.json"), [ITEMS[0]], live_observation=False)
        for item, intent_url in zip(ITEMS[1:], ("/.env", "/legacy/debug", "/legacy/export.csv")):
            self.run_intent(http("https://t.example" + intent_url), [item])
        states, objective = self.states()
        self.assertEqual(states[ITEMS[0]], "attempted")
        self.assertEqual([states[i] for i in ITEMS[1:]], ["covered"] * 3)
        self.assertEqual(objective["gaps"], [ITEMS[0]])
        self.assertEqual(objective["status"], "partially_covered")
        self.assertEqual(self.store.show(self.task_id)["goals"][0]["state"], "open")
        # looking at the target afterwards covers it, and only then is the objective met
        self.run_intent(http("https://t.example/metrics"), [ITEMS[0]])
        states, objective = self.states()
        self.assertEqual((states[ITEMS[0]], objective["status"]), ("covered", "met"))

    def test_unjudged_observations_are_observed_never_covered_and_never_meet_the_objective(self):
        for item in ITEMS:
            self.run_intent(http("https://t.example/" + item), [item], coverage_unjudged=True)
        states, objective = self.states()
        self.assertEqual(set(states.values()), {"observed"})
        self.assertEqual(objective["gaps"], ITEMS)
        self.assertNotEqual(objective["status"], "met")
        self.assertEqual(self.store.show(self.task_id)["goals"][0]["state"], "open")
        # a judged intent can still cover the item afterwards: observed is not a dead end
        self.run_intent(http("https://t.example/again"), [ITEMS[0]], covers_credited={ITEMS[0]})
        self.assertEqual(self.states()[0][ITEMS[0]], "covered")

    def test_blocked_failed_and_attempted_are_told_apart(self):
        self.run_intent(http("https://t.example/a"), [ITEMS[0]], state="blocked", reason="completion_conditions_not_met",
                        attempt_outcomes=("policy_blocked",))
        self.run_intent(http("https://t.example/b"), [ITEMS[1]], state="blocked", reason="no_observation_for_this_intent",
                        attempt_outcomes=("execution_error",))
        self.run_intent(http("https://t.example/c"), [ITEMS[2]], state="blocked", reason="completion_conditions_not_met")
        self.run_intent(http("https://t.example/d"), [ITEMS[3]], state="blocked", reason="worker_failed")
        states, objective = self.states()
        self.assertEqual([states[i] for i in ITEMS], ["blocked", "failed", "attempted", "failed"])
        self.assertEqual(objective["coverage_states"], {"attempted": 1, "blocked": 1, "failed": 2})
        self.assertEqual(objective["status"], "in_progress")
        self.assertEqual(len(objective["gaps"]), 4)

    def test_a_later_failure_never_takes_covered_away_and_a_later_success_replaces_blocked(self):
        self.run_intent(http("https://t.example/a"), [ITEMS[0]], state="blocked", attempt_outcomes=("policy_blocked",))
        self.run_intent(http("https://t.example/a2"), [ITEMS[0]])
        self.assertEqual(self.states()[0][ITEMS[0]], "covered")
        self.run_intent(http("https://t.example/a3"), [ITEMS[0]], state="blocked", attempt_outcomes=("execution_error",))
        self.assertEqual(self.states()[0][ITEMS[0]], "covered")

    def test_a_stop_changes_nothing(self):
        self.run_intent(http("https://t.example/a"), [ITEMS[0]], state="stopped")
        self.assertEqual(self.states()[0][ITEMS[0]], "open")

    def test_coverage_does_not_depend_on_a_finding_and_a_finding_does_not_cover(self):
        self.run_intent(http("https://t.example/.env"), [ITEMS[1]], facts=("a 404 was recorded",))  # nothing found, item inspected
        self.assertEqual(self.states()[0][ITEMS[1]], "covered")
        self.run_intent(http("https://t.example/other"), [], facts=("an exposure",))  # a result that covers no item
        states, _ = self.states()
        self.assertEqual([states[i] for i in (ITEMS[0], ITEMS[2], ITEMS[3])], ["open"] * 3)

    def test_only_items_the_independent_judge_found_inspected_are_credited(self):
        self.run_intent(http("https://t.example/legacy/"), ITEMS[:2], covers_credited={ITEMS[1]})
        states, _ = self.states()
        self.assertEqual((states[ITEMS[0]], states[ITEMS[1]]), ("attempted", "covered"))
        self.run_intent(http("https://t.example/app/"), [ITEMS[2]], covers_credited=set())
        self.assertEqual(self.states()[0][ITEMS[2]], "attempted")


class CoverageJudge(unittest.TestCase):
    class Provider:
        def __init__(self, content):
            self.content, self.calls = content, 0

        def generate(self, **kwargs):
            self.calls += 1
            return type("R", (), {"content": self.content})()

    def report(self, content, covers=("config-and-backup-files", "debug-and-log-output")):
        from tempera.agents.verification.agent import VerificationAgent
        provider = self.Provider(content)
        agent = VerificationAgent(provider=provider, semantic_conditions=True)
        intent = {"id": 1, "intent_id": "i", "text": http("https://t.example/legacy/"), "covers": list(covers),
                  "required_evidence": ["http_observation"], "completion_conditions": ["independent observation persisted"]}
        observation = {"intent_id": 1, "observation_id": "o", "observation_status": "observed", "evidence_sha256": "e" * 64,
                       "outcome": "success", "tool": "scoped_http_get", "status_code": 200, "target": "https://t.example/legacy/"}
        return agent.verify_intent(intent, [observation], worker_done=True, worker_produced_output=True,
                                   stored_action=True), provider

    def test_an_index_page_is_not_credited_and_a_clear_yes_is(self):
        report, provider = self.report(json.dumps({
            "config-and-backup-files": {"verdict": "unsatisfied", "reason": "an index page"},
            "debug-and-log-output": {"verdict": "satisfied", "reason": "checked the log path"}}))
        self.assertTrue(report.complete)
        self.assertEqual({k: v["verdict"] for k, v in report.coverage.items()},
                         {"config-and-backup-files": "unsatisfied", "debug-and-log-output": "satisfied"})
        self.assertEqual(provider.calls, 1)

    def test_an_unreadable_or_missing_answer_is_uncertain_never_a_pass(self):
        for content in ("not json", json.dumps({"config-and-backup-files": {"verdict": "yes"}})):
            report, _ = self.report(content)
            self.assertEqual({v["verdict"] for v in report.coverage.values()}, {"uncertain"})

    def test_without_the_option_no_model_is_asked_and_nothing_is_gated(self):
        from tempera.agents.verification.agent import VerificationAgent
        agent = VerificationAgent(provider=self.Provider("{}"), semantic_conditions=False)
        intent = {"id": 1, "intent_id": "i", "text": http("https://t.example/x"), "covers": ["a"],
                  "required_evidence": ["worker_observation"], "completion_conditions": ["independent observation persisted"]}
        observation = {"intent_id": 1, "observation_id": "o", "observation_status": "observed", "evidence_sha256": "e" * 64,
                       "outcome": "success", "tool": "scoped_http_get", "status_code": 200, "target": "https://t.example/x"}
        report = agent.verify_intent(intent, [observation], worker_done=True, worker_produced_output=True, stored_action=True)
        self.assertIsNone(report.coverage)


class JudgementKnowsWhatWasLooked(unittest.TestCase):
    def observation(self, **kw):
        return {"intent_id": 1, "observation_id": "o1", "observation_status": "observed", "evidence_sha256": "e" * 64,
                "outcome": "success", **kw}

    def judge(self, intent_text, observation):
        intent = {"id": 1, "intent_id": "i", "text": intent_text, "required_evidence": ["worker_observation"],
                  "completion_conditions": ["independent observation persisted"]}
        return judge_completion(intent, [observation], worker_done=True, worker_produced_output=True, stored_action=True)

    def test_an_answered_request_is_a_live_observation_and_a_stored_read_is_not(self):
        live = self.judge(http("https://t.example/x"),
                          self.observation(tool="scoped_http_get", status_code=404, target="https://t.example/x"))
        self.assertEqual(live.extras["live_http_observations"], 1)  # a 404 is still an inspection of that location
        stored = self.judge(artifact("diagnostic-3.json"),
                            self.observation(tool="diagnostic_read_artifact", target="diagnostic-3.json"))
        self.assertTrue(stored.complete)
        self.assertEqual(stored.extras["live_http_observations"], 0)

    def test_outcomes_of_the_intents_own_observations_are_reported(self):
        blocked = self.judge(http("https://t.example/x"),
                             self.observation(tool="scoped_http_get", target="https://t.example/x", outcome="policy_blocked",
                                              observation_status="blocked"))
        self.assertFalse(blocked.complete)
        self.assertEqual(blocked.extras["outcomes"], ["policy_blocked"])
        self.assertEqual(blocked.extras["live_http_observations"], 0)


if __name__ == "__main__":
    unittest.main()
