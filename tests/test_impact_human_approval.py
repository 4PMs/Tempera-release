"""An Impact-aware RoE `require_approval` is a person's decision: the AI judge may comment, never approve or reject."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from tempera.agent.action_boundary import HttpAction
from tempera.agent.aitl import ApprovalGate, Verdict
from tempera.agent.coordination import IntentRequest
from tempera.agent.intercept import consume_approval, decide_pending, list_pending, review_action
from tempera.db.tasks import TaskStore


class _Judge:
    def __init__(self, action="allow"):
        self.action, self.calls = action, 0

    def judge(self, action):
        self.calls += 1
        return Verdict(self.action, f"{self.action} read_only=yes")


class HumanOnlyApprovalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.dir = Path(self.temp.name)
        self.store = TaskStore(self.dir / "tasks.sqlite3")
        self.task_id = self.store.create("assessment", "complete the assessment")
        self.store.admit(self.task_id, ready=True)
        self.store.bootstrap(self.task_id, goals=["assessment complete"])
        self.store.apply_plan(self.task_id, observed_worker_revision=0, intents=(IntentRequest("probe", intent_id="probe"),))
        self.intent = self.store.claim_next(self.task_id, "worker-1")["id"]
        self.action = HttpAction("GET", "http://t.test/app/checkout", "read the checkout page")

    def tearDown(self):
        self.temp.cleanup()

    def _gate(self, judge, wait=0.4):
        return ApprovalGate(self.dir, self.dir, judge, default_aitl=True, wait_seconds=wait, poll_seconds=0.02)

    def _ask(self, action=None, *, human_only=True):
        return review_action(self.store, self.task_id, self.intent, action or self.action, require_approval=True, human_only=human_only)

    def _state(self, pending_id):
        return next(row for row in list_pending(self.dir) if row["id"] == pending_id)

    def test_ai_judge_only_recommends_and_the_wait_times_out_without_running(self):
        judge = _Judge("allow")
        verdict, pending_id = self._ask()
        self.assertEqual(verdict, "ask")
        result = self._gate(judge).resolve(self.store, self.task_id, self.intent, "worker-1", self.action, verdict, pending_id, True,
                                           human_only=True)
        self.assertEqual(result, ("ask", pending_id))
        self.assertEqual(judge.calls, 1)  # asked once, not on every poll
        row = self._state(pending_id)
        self.assertEqual(row["state"], "timed_out")
        self.assertTrue(row["reason"].startswith("AI recommendation (not a decision)"))
        self.assertNotEqual(row["decided_by"], "aitl")
        # a timed-out request is never run and is not asked again
        self.assertEqual(self._ask()[0], "deny")

    def test_the_ordinary_ai_approval_is_unchanged(self):
        verdict, pending_id = self._ask(human_only=False)
        result = self._gate(_Judge("allow")).resolve(self.store, self.task_id, self.intent, "worker-1", self.action, verdict,
                                                     pending_id, True)
        self.assertEqual(result[0], "allow")
        self.assertEqual(self._state(pending_id)["decided_by"], "aitl")

    def test_no_path_but_a_person_can_decide_a_human_only_row(self):
        _, pending_id = self._ask()
        for approved in (True, False):
            with self.assertRaises(ValueError):
                decide_pending(self.dir, pending_id, approved=approved, decided_by="aitl")
        db = sqlite3.connect(self.dir / "tasks.sqlite3", isolation_level=None)
        if True:
            for who in ("aitl", "worker-2", None):
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute("UPDATE intercept_pending SET state='approved', decided_by=? WHERE id=?", (who, pending_id))
            with self.assertRaises(sqlite3.IntegrityError):  # the requirement cannot be switched off
                db.execute("UPDATE intercept_pending SET human_only=0 WHERE id=?", (pending_id,))
            with self.assertRaises(sqlite3.IntegrityError):  # nor a row inserted already approved
                db.execute("INSERT INTO intercept_pending(task_id,intent_id,action_digest,state,human_only,decided_by) "
                           "VALUES(?,?,?,?,1,'aitl')", (self.task_id, self.intent, "x", "approved"))
        db.close()
        self.assertEqual(self._state(pending_id)["state"], "pending")
        decide_pending(self.dir, pending_id, approved=True, decided_by="human")
        self.assertEqual(self._ask()[0], "allow")
        consume_approval(self.store, pending_id)
        self.assertEqual(self._ask()[0], "deny")  # one approval, one run

    def test_a_row_approved_by_anyone_else_is_not_a_persons_approval(self):
        _, pending_id = self._ask(human_only=False)  # an ordinary row the AI approved...
        decide_pending(self.dir, pending_id, approved=True, decided_by="aitl")
        self.assertEqual(self._ask(human_only=True)[0], "deny")  # ...does not satisfy a human-only requirement

    def test_an_expired_request_is_never_an_approval_and_asking_again_makes_a_new_request(self):
        verdict, pending_id = self._ask()
        db = sqlite3.connect(self.dir / "tasks.sqlite3", isolation_level=None)   # what a pause or restart does to a waiting request
        db.execute("UPDATE intercept_pending SET state='expired', decided_by='system' WHERE id=?", (pending_id,))
        db.close()
        verdict, again = self._ask()                                   # the same intent asks for the same action again
        self.assertEqual((verdict, again), ("ask", pending_id))
        row = self._state(pending_id)
        self.assertEqual((row["state"], row["decided_by"], row["human_only"]), ("pending", None, 1))
        self.assertEqual(len(list_pending(self.dir)), 1)
        decide_pending(self.dir, pending_id, approved=True, decided_by="human")      # only a person's decision lets it run
        self.assertEqual(self._ask()[0], "allow")

    def test_a_person_rejecting_blocks_the_action(self):
        _, pending_id = self._ask()
        decide_pending(self.dir, pending_id, approved=False, decided_by="human")
        self.assertEqual(self._ask()[0], "deny")

    def test_a_denial_holds_for_the_task_even_under_another_intent(self):
        _, pending_id = self._ask()
        decide_pending(self.dir, pending_id, approved=False, decided_by="human")
        self.store.apply_plan(self.task_id, observed_worker_revision=0, intents=(IntentRequest("again", intent_id="again"),))
        self.store.apply_worker_result(self.task_id, self.intent, "worker-1", state="blocked", reason="x")
        other = self.store.claim_next(self.task_id, "worker-1")["id"]
        verdict, row = review_action(self.store, self.task_id, other, self.action, require_approval=True, human_only=True)
        self.assertEqual((verdict, row), ("deny", pending_id))
        self.assertEqual(len(list_pending(self.dir)), 1)  # no second card for the person

    def test_an_approval_covers_exactly_the_approved_action(self):
        _, pending_id = self._ask()
        decide_pending(self.dir, pending_id, approved=True, decided_by="human")
        other = HttpAction("GET", "http://t.test/app/checkout", "read the checkout page", query={"id": "2"})
        verdict, other_id = self._ask(other)
        self.assertEqual(verdict, "ask")
        self.assertNotEqual(other_id, pending_id)

    def test_stopping_while_waiting_runs_nothing(self):
        verdict, pending_id = self._ask()
        self.store.worker_still_active = lambda *a, **k: False
        result = self._gate(_Judge("allow"), wait=5).resolve(self.store, self.task_id, self.intent, "worker-1", self.action,
                                                            verdict, pending_id, True, human_only=True)
        self.assertEqual(result[0], "ask")
        self.assertEqual(self._state(pending_id)["state"], "pending")


if __name__ == "__main__":
    unittest.main()
