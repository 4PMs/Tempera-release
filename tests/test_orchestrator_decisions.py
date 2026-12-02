import json
import tempfile
import unittest
from pathlib import Path

from tempera.agent.coordination import IntentRequest, PlanResult, TaskCoordinator, WorkerResult
from tempera.db.tasks import TaskStore
from tempera.orchestration.coverage import CoverageEvaluator
from tempera.orchestration.decision_engine import DecisionEngine, RouteDecision
from tempera.orchestration.service import OrchestratorService
from tempera.orchestration.state_contract import OrchestratorStateContract


def http(url):
    return json.dumps({"kind": "http_get", "url": url, "purpose": "check"}, sort_keys=True)


class DecisionEngineTests(unittest.TestCase):
    def setUp(self):
        self.engine = DecisionEngine()
        self.base = {
            "status": "created", "bootstrapped": 1, "queued": 0,
            "open_goal_ids": [1], "objectives": [{
                "objective_id": "obj-1", "status": "open", "gaps": ["headers"],
                "coverage": [{"item": "headers", "lifecycle_state": "uncovered"}],
            }], "intents": [], "verification_feedback": [],
        }

    def test_open_coverage_without_admitted_work_requests_replan(self):
        decision = self.engine.decide(self.base)
        self.assertEqual((decision.route, decision.reason_code),
                         ("request_replan", "uncovered_customer_objective"))

    def test_running_work_is_awaited_before_replanning(self):
        state = {**self.base, "intents": [{"id": 7, "intent_id": "inspect", "state": "running"}]}
        self.assertEqual(self.engine.decide(state).route, "await_result")

    def test_stall_prevents_unstarted_work_from_being_dispatched(self):
        state = {**self.base, "intents": [{"id": 7, "intent_id": "inspect", "state": "open"}]}
        decision = self.engine.decide(state, stalled=True)
        self.assertEqual((decision.route, decision.reason_code), ("request_replan", "progress_stalled"))

    def test_policy_restricted_coverage_requests_a_new_safe_route(self):
        state = {**self.base, "objectives": [{
            **self.base["objectives"][0],
            "coverage": [{"item": "headers", "lifecycle_state": "restricted"}],
        }]}
        decision = self.engine.decide(state)
        self.assertEqual((decision.route, decision.reason_code),
                         ("request_replan", "coverage_restricted_by_policy"))

    def test_actual_gateway_violation_has_highest_precedence(self):
        decision = self.engine.decide(self.base, budget_exhausted=True, actual_policy_violation=True)
        self.assertEqual(decision.route, "stop_policy_violation")


class OrchestratorServiceTests(unittest.TestCase):
    def test_coverage_evaluator_is_storage_independent(self):
        evaluator = CoverageEvaluator()
        self.assertEqual(evaluator.evaluate("open", []), "uncovered")
        self.assertEqual(evaluator.evaluate("open", [{"state": "open"}]), "planned")
        self.assertEqual(evaluator.evaluate("open", [{"state": "running"}]), "in_progress")
        self.assertEqual(evaluator.evaluate(
            "open", [{"state": "blocked", "status_reason": "policy_restricted"}]), "restricted")
        self.assertEqual(evaluator.evaluate(
            "covered", [], verification_verdict="verified"), "verified")

    def test_service_groups_decision_and_violation_sources_without_storage(self):
        marker = object()

        class Monitor:
            def poll(self):
                return marker

        service = OrchestratorService(violation_monitor=Monitor())
        state = {
            "status": "created", "bootstrapped": 1, "queued": 0,
            "open_goal_ids": [1], "objectives": [],
            "intents": [{"id": 2, "state": "open"}], "verification_feedback": [],
        }
        self.assertEqual(service.decide(state).route, "dispatch_next_task")
        self.assertIs(service.poll_violation(), marker)

    def test_contract_preserves_extensions_and_derives_open_goals_for_v1_compatibility(self):
        state = {
            "status": "created", "bootstrapped": 1, "queued": 0,
            "goals": [{"id": 11, "state": "open"}], "objectives": [],
            "intents": [], "verification_feedback": [],
            "customer_extension": {"business_unit": "payments"},
        }
        normalized = OrchestratorStateContract().normalize(state)
        self.assertEqual(normalized["open_goal_ids"], [11])
        self.assertEqual(normalized["customer_extension"], state["customer_extension"])
        self.assertEqual(normalized["orchestration_schema_version"], "1")

    def test_missing_critical_state_stops_instead_of_becoming_complete(self):
        decision = OrchestratorService().decide({
            "bootstrapped": 1, "queued": 0, "open_goal_ids": [],
            "objectives": [], "intents": [], "verification_feedback": [],
        })
        self.assertEqual((decision.route, decision.reason_code),
                         ("stop_invalid_state", "orchestrator_state_invalid"))
        self.assertIn("status is missing or unsupported", decision.detail["errors"])

    def test_unknown_future_schema_stops_with_an_explicit_reason(self):
        decision = OrchestratorService().decide({
            "orchestration_schema_version": "99", "status": "created",
            "bootstrapped": 1, "queued": 0, "open_goal_ids": [1],
            "objectives": [], "intents": [], "verification_feedback": [],
        })
        self.assertEqual(decision.route, "stop_invalid_state")
        self.assertIn("unsupported orchestration_schema_version: 99", decision.detail["errors"])


class OrchestrationJournalAndCoverageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = TaskStore(Path(self.temp.name) / "tasks.sqlite3")
        self.task_id = self.store.create("assessment", "assess")
        self.store.admit(self.task_id, ready=True)
        self.store.bootstrap(
            self.task_id, goals=["review headers"],
            objectives=[{"coverage": ["headers"], "asset_scope": ["https://t.example/"]}],
        )
        self.objective_id = f"obj-{self.task_id}-1"

    def tearDown(self):
        self.temp.cleanup()

    def test_identical_consecutive_route_decisions_are_deduplicated(self):
        decision = RouteDecision("request_replan", "uncovered_customer_objective", {"gap": "headers"})
        first = self.store.record_orchestration_decision(self.task_id, decision)
        second = self.store.record_orchestration_decision(self.task_id, decision)
        self.assertEqual(first, second)
        self.assertEqual(len(self.store.show(self.task_id)["orchestration_decisions"]), 1)

    def test_task_store_exposes_the_versioned_orchestrator_contract(self):
        state = self.store.show(self.task_id)
        self.assertEqual(state["orchestration_schema_version"], "1")
        self.assertIn("open_goal_ids", state)
        self.assertIn("objectives", state)
        self.assertIn("intents", state)

    def test_invalid_state_route_stops_the_coordinator_without_executing_work(self):
        calls = []

        class InvalidStateService:
            @staticmethod
            def poll_violation():
                return None

            @staticmethod
            def decide(_state, **_context):
                return RouteDecision("stop_invalid_state", "orchestrator_state_invalid", {
                    "errors": ["status is missing or unsupported"],
                })

        coordinator = TaskCoordinator(
            self.store, lambda _state: PlanResult(),
            lambda *_args: calls.append("worker") or WorkerResult(state="done"),
            orchestrator_service=InvalidStateService(),
        )
        self.assertEqual(coordinator.run(self.task_id, max_steps=1), "failed")
        self.assertEqual(coordinator.stop_reason, "invalid_orchestrator_state")
        self.assertEqual(calls, [])
        self.assertEqual(self.store.show(self.task_id)["status"], "failed")

    def test_coverage_lifecycle_is_derived_from_intent_and_verification_state(self):
        self.store.apply_plan(self.task_id, observed_worker_revision=0, intents=(IntentRequest(
            http("https://t.example/"), intent_id="headers", objective_id=self.objective_id,
            covers=("headers",),
        ),))
        coverage = self.store.show(self.task_id)["objectives"][0]["coverage"][0]
        self.assertEqual(coverage["lifecycle_state"], "planned")

        intent = self.store.claim_next(self.task_id, "worker-1")
        coverage = self.store.show(self.task_id)["objectives"][0]["coverage"][0]
        self.assertEqual(coverage["lifecycle_state"], "in_progress")

        self.store.save_verification_feedback(
            self.task_id, intent["id"], {"intent_id": "headers", "verdict": "verified", "reason": "conditions_met"})
        self.store.apply_worker_result(
            self.task_id, intent["id"], "worker-1", facts=("headers observed",),
            evidence_refs=("a" * 64,),
        )
        coverage = self.store.show(self.task_id)["objectives"][0]["coverage"][0]
        self.assertEqual(coverage["lifecycle_state"], "verified")

    def test_policy_denial_is_visible_as_restricted_coverage(self):
        self.store.apply_plan(self.task_id, observed_worker_revision=0, intents=(IntentRequest(
            http("https://t.example/"), intent_id="headers", objective_id=self.objective_id,
            covers=("headers",),
        ),))
        self.assertIsNone(self.store.claim_next(self.task_id, "worker-1", eligible=lambda _intent: "not_allowed"))
        coverage = self.store.show(self.task_id)["objectives"][0]["coverage"][0]
        self.assertEqual(coverage["lifecycle_state"], "restricted")

    def test_coordinator_journals_replan_dispatch_and_completion(self):
        def planner(state):
            if not state["intents"]:
                return PlanResult(intents=(IntentRequest(
                    http("https://t.example/"), intent_id="headers", objective_id=self.objective_id,
                    covers=("headers",),
                ),))
            return PlanResult()

        status = TaskCoordinator(
            self.store, planner,
            lambda *_args: WorkerResult(state="done", facts=("headers observed",)),
        ).run(self.task_id, max_steps=4)
        self.assertEqual(status, "done")
        decisions = self.store.show(self.task_id)["orchestration_decisions"]
        routes = [item["route"] for item in decisions]
        self.assertIn("request_replan", routes)
        self.assertIn("await_result", routes)
        self.assertEqual(routes[-1], "complete")


if __name__ == "__main__":
    unittest.main()
