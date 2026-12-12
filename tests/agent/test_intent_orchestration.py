import tempfile
import unittest
from pathlib import Path

from tempera.agent.coordination import IntentRequest, PlanResult, TaskCoordinator, WorkerResult
from tempera.db.tasks import TaskStore


class IntentContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = TaskStore(Path(self.temp.name) / "tasks.sqlite3")
        self.task_id = self.store.create("assessment", "complete the assessment")
        self.store.admit(self.task_id, ready=True)
        self.store.bootstrap(self.task_id, goals=["assessment complete"])

    def tearDown(self):
        self.temp.cleanup()

    def test_dependency_is_not_claimable_until_predecessor_is_done(self):
        self.store.apply_plan(
            self.task_id,
            observed_worker_revision=0,
            intents=(
                IntentRequest("discover", intent_id="discover", required_evidence=("http_observation",)),
                IntentRequest("verify", intent_id="verify", depends_on=("discover",)),
            ),
        )
        first = self.store.claim_next(self.task_id, "worker-1")
        self.assertEqual(first["intent_id"], "discover")
        self.assertIsNone(self.store.claim_next(self.task_id, "worker-2"))
        self.store.apply_worker_result(
            self.task_id, first["id"], "worker-1", facts=("observed",),
        )
        second = self.store.claim_next(self.task_id, "worker-2")
        self.assertEqual(second["intent_id"], "verify")
        self.assertEqual(second["depends_on"], ["discover"])

    def test_attack_phase_is_persisted_for_specialist_assignment(self):
        self.store.apply_plan(
            self.task_id,
            observed_worker_revision=0,
            intents=(IntentRequest("validate", intent_id="validate", attack_phase="exploitation"),),
        )
        intent = self.store.show(self.task_id)["intents"][0]
        self.assertEqual(intent["attack_phase"], "exploitation")

    def test_cyclic_dependencies_are_rejected_atomically(self):
        with self.assertRaisesRegex(ValueError, "cyclic"):
            self.store.apply_plan(
                self.task_id,
                observed_worker_revision=0,
                intents=(
                    IntentRequest("a", intent_id="a", depends_on=("b",)),
                    IntentRequest("b", intent_id="b", depends_on=("a",)),
                ),
            )
        self.assertEqual(self.store.show(self.task_id)["intents"], [])

    def test_a_repeated_intent_id_is_kept_as_new_work_instead_of_failing_the_round(self):
        """A Planner that restates an id it already used (common when several workers re-plan at once) must not end the
        Run: the work is admitted under the new node's own id."""
        self.store.apply_plan(self.task_id, observed_worker_revision=0,
                              intents=(IntentRequest("first pass", intent_id="reused"),))
        created = self.store.apply_plan(
            self.task_id,
            observed_worker_revision=0,
            intents=(
                IntentRequest("repeat of the same label", intent_id="reused"),
                IntentRequest("same label again", intent_id="reused"),
            ),
        )
        self.assertEqual(len(created), 2)
        intents = self.store.show(self.task_id)["intents"]
        self.assertEqual(len(intents), 3)
        self.assertEqual(len({intent["intent_id"] for intent in intents}), 3)
        self.assertEqual(intents[0]["intent_id"], "reused")


class IntentCompletionTests(unittest.TestCase):
    def test_worker_done_without_observation_is_blocked(self):
        with tempfile.TemporaryDirectory() as temp:
            store = TaskStore(Path(temp) / "tasks.sqlite3")
            task_id = store.create("assessment", "complete")
            store.admit(task_id, ready=True)
            store.bootstrap(task_id, goals=["complete"])

            def planner(state):
                if not state["intents"]:
                    return PlanResult(intents=(IntentRequest("work", intent_id="work"),))
                return PlanResult()

            def worker(_state, _intent, _context):
                return WorkerResult(state="done")

            status = TaskCoordinator(
                store, planner, worker,
                intent_completion_verifier=lambda _state, _intent, _result: False,
            ).run(task_id, max_steps=10)   # room for the bounded re-plans an empty plan gets while the goal is open
            self.assertIn(status, {"waiting", "no_executable_intent"})
            intent = store.show(task_id)["intents"][0]
            self.assertEqual(intent["state"], "blocked")
            self.assertEqual(intent["status_reason"], "completion_unverified")


if __name__ == "__main__":
    unittest.main()
