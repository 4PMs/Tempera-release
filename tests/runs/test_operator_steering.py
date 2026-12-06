"""Steering a running task: received -> handed to Strategy at a safe boundary -> applied (or rejected / failed), with the work that
had not started set aside and the new plan scored first. Nothing here widens what the task may do."""
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path

from tempera.agent.coordination import IntentRequest, PlanResult
from tempera.agents.strategy.planner import AssessmentPlanner
from tempera.db.tasks import TaskStore
from tempera.intents.scheduling import score_intent


def http(url):
    return json.dumps({"kind": "http_get", "url": url, "purpose": "check"}, sort_keys=True)


class Steering(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = TaskStore(Path(self.temp.name) / "tasks.sqlite3")
        self.task = self.store.create("assessment", "assess")
        self.store.admit(self.task, ready=True)
        self.store.bootstrap(self.task, goals=["assess the site"])
        self.store.apply_plan(self.task, observed_worker_revision=0, intents=(
            IntentRequest(http("http://t.test/a"), intent_id="a"), IntentRequest(http("http://t.test/b"), intent_id="b")))

    def states(self):
        return {i["intent_id"]: i["state"] for i in self.store.show(self.task)["intents"]}

    def test_an_instruction_is_queued_then_handed_over_once_with_unstarted_work_set_aside(self):
        first = self.store.claim_next(self.task, "w1")          # a is running; b has not started
        steer = self.store.add_instruction(self.task, "focus on the admin area")
        self.assertEqual(self.store.queued_instruction_count(self.task), 1)
        claimed, set_aside = self.store.claim_instructions(self.task)
        self.assertEqual([c["text"] for c in claimed], ["focus on the admin area"])
        self.assertEqual([s["intent_id"] for s in set_aside], ["b"])
        self.assertEqual(self.states(), {"a": "running", "b": "stopped"})   # running work is never touched
        row = self.store.show(self.task)["instruction_log"][0]
        self.assertEqual((row["id"], row["state"]), (steer, "processing"))
        self.assertEqual(self.store.claim_instructions(self.task), ([], []))   # handed over once
        self.store.finish_instructions([steer], "applied", None, ["admin"])
        row = self.store.show(self.task)["instruction_log"][0]
        self.assertEqual((row["state"], json.loads(row["intent_ids"])), ("applied", ["admin"]))
        self.assertTrue(first)

    def test_nothing_is_handed_over_while_paused_and_it_waits(self):
        self.store.add_instruction(self.task, "look at /admin")
        self.assertTrue(self.store.pause(self.task))
        self.assertEqual(self.store.claim_instructions(self.task), ([], []))
        self.assertEqual(self.store.queued_instruction_count(self.task), 1)
        self.store.resume(self.task)
        self.assertEqual(len(self.store.claim_instructions(self.task)[0]), 1)

    def test_an_interrupted_plan_puts_the_instruction_back_in_the_queue(self):
        steer = self.store.add_instruction(self.task, "x")
        self.store.claim_instructions(self.task)
        self.store.requeue_instructions([steer])
        self.assertEqual(self.store.show(self.task)["instruction_log"][0]["state"], "queued")

    def test_only_the_operator_steers_and_a_finished_task_does_not_take_it(self):
        with self.assertRaises(ValueError):
            self.store.add_instruction(self.task, "x", source="worker")
        with self.assertRaises(ValueError):
            self.store.add_instruction(self.task, "   ")
        self.store.set_terminal(self.task, "done")
        self.store.add_instruction(self.task, "late")
        row = self.store.show(self.task)["instruction_log"][0]
        self.assertEqual((row["state"], row["reason"]), ("rejected", "run_not_active"))
        self.assertEqual(self.store.queued_instruction_count(self.task), 0)

    def test_the_log_is_not_mistaken_for_a_new_instruction_in_later_plans(self):
        self.store.add_instruction(self.task, "focus on the admin area")
        self.store.claim_instructions(self.task)
        state = self.store.show(self.task)
        self.assertNotIn("operator_instructions", state)   # only a freshly claimed instruction steers a plan
        self.assertEqual([i["text"] for i in state["instruction_log"]], ["focus on the admin area"])

    def test_work_planned_for_an_instruction_is_scored_first(self):
        base = {"text": http("http://t.test/x"), "required_evidence": ["http_observation"]}
        plain = score_intent({**base, "plan_version": "1"}, objectives={}, seen_signatures=set(), failed_attempts={})
        steered = score_intent({**base, "plan_version": "steer-3"}, objectives={}, seen_signatures=set(), failed_attempts={})
        self.assertGreater(steered.total, plain.total + 30)


class InARun(unittest.TestCase):
    """The real runner, Coordinator, Strategy Planner, TaskStore and boundary; only the model is scripted. The operator speaks
    while the first plan is being made, and the instruction has to reach the next Strategy call and come out the other side."""

    def scenario(self, steer_text, second_plan):
        from tests.agent.test_planner_intent_contracts import PlannerContracts, Scripted, get
        base_case = PlannerContracts("scenario")
        base_case.addCleanup = self.addCleanup
        prompts = []

        class Model(Scripted):
            def generate(self, system_prompt, user_prompt, max_tokens=None, tools=None, **kw):
                if tools and any(t.get("function", {}).get("name") == "scoped_http_get" for t in tools):
                    prompts.append(user_prompt)
                    if self.n == 0:   # the operator speaks while the first plan is being made
                        TaskStore(next(Path(base_case.root).rglob("tasks.sqlite3"))).add_instruction(1, steer_text)
                return super().generate(system_prompt, user_prompt, max_tokens=max_tokens, tools=tools, **kw)

        def model(base):
            return Model([[get(base, "/metrics", intent_id="first")], second_plan(base)])

        base_case.root = Path(tempfile.mkdtemp())   # replaced by the scenario's own directory once it starts
        self.addCleanup(lambda: None)
        result = base_case.scenario(None, model=model)
        self.root = base_case.root
        return result, prompts

    def instructions(self):
        store = TaskStore(next(Path(self.root).rglob("tasks.sqlite3")), readonly=True)
        return store.show(1)["instruction_log"], {i["intent_id"]: i for i in store.show(1)["intents"]}

    def test_an_instruction_given_mid_run_reaches_strategy_and_its_plan_is_applied_first(self):
        from tests.agent.test_planner_intent_contracts import get
        result, prompts = self.scenario("look at the legacy pages only",
                                        lambda b: [get(b, "/legacy/", intent_id="legacy")])
        rows, intents = self.instructions()
        self.assertEqual([r["state"] for r in rows], ["applied"], str(rows)[:600] + " | " + str(result.get("error")))
        self.assertTrue(any("look at the legacy pages only" in p for p in prompts))
        self.assertEqual(intents["legacy"]["plan_version"], f"steer-{rows[0]['id']}")
        self.assertEqual(json.loads(rows[0]["intent_ids"]), ["legacy"])
        self.assertNotEqual(result.get("status"), "failed", result)

    def test_an_instruction_that_leads_outside_the_scope_is_rejected_and_the_task_goes_on(self):
        from tests.agent.test_planner_intent_contracts import get
        result, _ = self.scenario("also test http://other.example/admin",
                                  lambda b: [("scoped_http_get", {"url": "http://other.example/admin", "purpose": "x",
                                                                  "intent_id": "out"})])
        rows, intents = self.instructions()
        self.assertEqual(rows[0]["state"], "rejected", str(rows)[:600] + " | " + str(result.get("error")))
        self.assertNotIn("out", intents)
        self.assertNotEqual(result.get("status"), "failed", result)


if __name__ == "__main__":
    unittest.main()
