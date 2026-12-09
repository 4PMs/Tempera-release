"""While an action waits for an approval the Planner does not re-propose it or re-plan on a timer.

In the 2026-12-02 evaluation two Workers each waited for a person; the Planner went on every 5 seconds, queued the same four
actions again and again (38 copies) and spent the whole token budget (128,013 tokens in 184 s) before anyone could decide.
"""
import json
import tempfile
import unittest
from pathlib import Path

from tempera.agent.action_boundary import HttpAction
from tempera.agent.coordination import IntentRequest
from tempera.agent.intercept import decide_pending, review_action
from tempera.agents.strategy.planner import AssessmentPlanner
from tempera.db.tasks import TaskStore


def http(url):
    return json.dumps({"kind": "http_get", "url": url, "purpose": "check"}, sort_keys=True)


class WaitingForApproval(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.dir = Path(self.temp.name)
        self.store = TaskStore(self.dir / "tasks.sqlite3")
        self.task_id = self.store.create("assessment", "assess")
        self.store.admit(self.task_id, ready=True)
        self.store.bootstrap(self.task_id, goals=["assess"])
        self.store.apply_plan(self.task_id, observed_worker_revision=0,
                              intents=(IntentRequest(http("http://t.test/app/checkout"), intent_id="a"),))
        self.intent = self.store.claim_next(self.task_id, "w1")["id"]

    def test_the_store_counts_actions_waiting_for_a_decision(self):
        self.assertEqual(self.store.approvals_waiting(self.task_id), 0)  # no approval table yet
        action = HttpAction("GET", "http://t.test/app/checkout", "read the checkout page")
        _, pending_id = review_action(self.store, self.task_id, self.intent, action, require_approval=True, human_only=True)
        self.assertEqual(self.store.approvals_waiting(self.task_id), 1)
        decide_pending(self.dir, pending_id, approved=False, decided_by="human")
        self.assertEqual(self.store.approvals_waiting(self.task_id), 0)

    def test_a_read_already_open_or_running_is_not_queued_again(self):
        state = self.store.show(self.task_id)
        again = IntentRequest(http("http://t.test/app/checkout"), intent_id="b")
        fresh = IntentRequest(http("http://t.test/app/metrics"), intent_id="c")
        same_in_batch = IntentRequest(http("http://t.test/app/metrics"), intent_id="d")
        kept = AssessmentPlanner._drop_work_already_queued([again, fresh, same_in_batch], state)
        self.assertEqual([request.intent_id for request in kept], ["c"])

    def test_a_read_that_is_finished_is_left_to_the_scheduler(self):
        self.store.apply_worker_result(self.task_id, self.intent, "w1", facts=("seen",))
        state = self.store.show(self.task_id)
        again = IntentRequest(http("http://t.test/app/checkout"), intent_id="b")
        self.assertEqual(len(AssessmentPlanner._drop_work_already_queued([again], state)), 1)


if __name__ == "__main__":
    unittest.main()
