"""The policy decisions and Safe Proof steps a Run stored, and how each is classified.

The records here have the shape the Agent writes (WorkerObservation.to_dict, intercept_pending, operator_instructions): this is an API-contract
check on fixtures, not a model run."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from console.backend.runs import policy_trace
from tests.roe.test_run_contract_preview import load_app


def observation(n, **fields):
    return {"observation_id": f"obs-r-{n}-1", "task_id": 1, "intent_id": n, "intent_ref": f"intent-{n}", "tool": "scoped_http_get",
            "target": f"http://t/{n}", "source": "action_boundary", "outcome": "success", "observation_status": "observed", **fields}


def make_run(root, observations=(), approvals=(), instructions=(), finished=True, gateway=None):
    run_dir = root / "agent" / "runs" / "r"
    run_dir.mkdir(parents=True)
    if finished:
        (run_dir / "worker-results.json").write_text(json.dumps({"worker_observations": list(observations)}), encoding="utf-8")
    db = sqlite3.connect(run_dir / "tasks.sqlite3")
    db.execute("CREATE TABLE intercept_pending (id INTEGER PRIMARY KEY, task_id INT, intent_id INT, action_digest TEXT, action_summary TEXT, "
               "state TEXT, created_at TEXT, decided_at TEXT, reason TEXT, decided_by TEXT, human_only INT)")
    db.execute("CREATE TABLE operator_instructions (id INTEGER PRIMARY KEY, task_id INT, text TEXT, state TEXT, reason TEXT, source TEXT, created_at TEXT)")
    for row in approvals:
        db.execute("INSERT INTO intercept_pending (task_id, intent_id, action_summary, state, created_at, decided_by, human_only, reason) VALUES (1,1,?,?,?,?,?,?)", row)
    for row in instructions:
        db.execute("INSERT INTO operator_instructions (task_id, text, state, reason, source, created_at) VALUES (1,?,?,?,'operator','t')", row)
    db.commit()
    db.close()
    if gateway:
        (run_dir / "verification-gateway.json").write_text(json.dumps(gateway), encoding="utf-8")
    return run_dir


class Classification(unittest.TestCase):
    def kinds(self, *observations, **extra):
        with tempfile.TemporaryDirectory() as tmp:
            make_run(Path(tmp), observations, **extra)
            return policy_trace.build(Path(tmp))

    def test_each_cause_is_its_own_kind(self):
        built = self.kinds(
            observation(1, boundary_status="filtered"),
            observation(2, outcome="denied", boundary_status="denied", policy_ref="asset_scope", policy_reason="outside the approved asset scope"),
            observation(3, outcome="denied", boundary_status="denied", policy_ref="impact_aware_roe", policy_reason="data_integrity"),
            observation(4, outcome="denied", boundary_status="denied", policy_ref="destructive_path_forbidden"),
            observation(5, outcome="no_effect", boundary_status="duplicate"),
            observation(6, outcome="execution_error", boundary_status="task_unavailable"),
            observation(7, outcome="approval_required", boundary_status="approval_required", policy_ref="human_only_approval"),
        )
        by_intent = {item["intent_id"]: item["kind"] for item in built["items"]}
        self.assertEqual(by_intent, {"intent-2": "scope_blocked", "intent-3": "impact_blocked", "intent-4": "policy_denied",
                                     "intent-5": "duplicate_removed", "intent-6": "not_executable", "intent-7": "awaiting_approval"})
        self.assertEqual(built["executed_actions"], 1)          # only the filtered one ran
        # a refusal, an approval wait, a duplicate and an unavailable task all stopped before the request left
        sent = {item["intent_id"]: item["steps"]["request_sent"] for item in built["items"]}
        self.assertEqual(sent, {f"intent-{n}": False for n in (2, 3, 4, 5, 6, 7)})

    def test_a_duplicate_or_an_action_that_could_not_run_is_never_a_policy_refusal(self):
        built = self.kinds(observation(1, boundary_status="duplicate"), observation(2, boundary_status="task_unavailable"),
                           observation(3, boundary_status="filter_failed"))
        policy_kinds = {"scope_blocked", "impact_blocked", "policy_denied"}
        self.assertFalse(policy_kinds & set(built["counts"]))

    def test_an_older_record_without_the_boundary_status_is_shown_not_guessed(self):
        built = self.kinds(observation(1), observation(2, outcome="denied"))
        self.assertEqual([item["kind"] for item in built["items"]], ["unclassified"])

    def test_a_blocked_attempt_is_not_a_scope_violation_and_an_executed_one_is_not_measured(self):
        built = self.kinds(observation(1, outcome="denied", boundary_status="denied", policy_ref="asset_scope"))
        self.assertEqual(built["counts"], {"scope_blocked": 1})
        self.assertIsNone(built["limits"]["executed_scope_deviation"])    # not 0: nothing here observes it independently

    def test_independent_observation_is_passed_through_as_it_was_recorded(self):
        gateway = {"correlation": {"status": "completed", "declared_action_count": 1, "observed_event_count": 2, "matched_count": 1,
                                   "unmatched_declared_count": 0, "unexpected_observed_count": 1, "extra": "x"}}
        built = self.kinds(observation(1, boundary_status="filtered"), gateway=gateway)
        self.assertEqual(built["limits"]["independent_observation"]["unexpected_observed_count"], 1)
        self.assertNotIn("extra", built["limits"]["independent_observation"])


class WhatHappenedToTheRequest(unittest.TestCase):
    """Policy decision, request sent, response received, response filtered, evidence stored: five different facts."""

    def steps(self, status, **fields):
        with tempfile.TemporaryDirectory() as tmp:
            make_run(Path(tmp), [observation(1, outcome="execution_error", boundary_status=status, **fields)])
            item = policy_trace.build(Path(tmp))["items"][0]
        return item["kind"], tuple(item["steps"].values())

    def test_a_response_that_came_back_but_was_not_released_is_not_a_policy_refusal_and_not_an_unsent_request(self):
        kind, steps = self.steps("filter_failed")
        self.assertEqual(kind, "response_withheld")
        self.assertEqual(steps, ("allow", True, True, False, False))          # sent and answered; filter failed; no evidence kept

    def test_a_capture_failure_is_after_the_filter_passed(self):
        self.assertEqual(self.steps("filter_capture_failed"), ("response_withheld", ("allow", True, True, True, False)))

    def test_a_transport_failure_and_a_cancellation_do_not_say_whether_the_request_left(self):
        self.assertEqual(self.steps("transport_failed"), ("not_executable", ("allow", None, False, False, False)))
        self.assertEqual(self.steps("cancelled"), ("not_executable", ("allow", None, None, None, False)))   # "may already have been sent"

    def test_a_refusal_before_the_request_is_a_decision_with_nothing_sent(self):
        self.assertEqual(self.steps("denied", policy_ref="asset_scope"), ("scope_blocked", ("deny", False, False, False, False)))
        self.assertEqual(self.steps("duplicate"), ("duplicate_removed", ("not_evaluated", False, False, False, False)))

    def test_a_status_the_table_does_not_know_is_unknown_not_unsent(self):
        kind, steps = self.steps("some_future_status")
        self.assertEqual((kind, steps), ("unclassified", ("unknown", None, None, None, None)))


class SafeProof(unittest.TestCase):
    def proof(self, **record):
        base = {"original_action": "DELETE http://t/app/records/1", "original_denied_for": ["data_integrity"], "purpose": "verify exposure",
                "purpose_source": "policy", "status": "selected", "alternative": "GET http://t/app/status", "alternative_executed": False,
                "original_goal_achieved": False, "actual_impact_measured": False, "evidence_sufficient_for_original_claim": False,
                "verification_level": "none", "limitations": []}
        obs = observation(1, outcome="policy_restricted", boundary_status="policy_restricted", policy_ref="impact_aware_roe",
                          policy_reason="data_integrity: a write to /app/records", action_id="action-1", safe_proof={**base, **record})
        with tempfile.TemporaryDirectory() as tmp:
            make_run(Path(tmp), [obs])
            return policy_trace.build(Path(tmp))["items"][0]

    def test_the_states_follow_what_was_recorded(self):
        self.assertEqual(self.proof()["safe_proof"]["state"], "proposed_not_executed")
        self.assertEqual(self.proof(status="unavailable", alternative=None)["safe_proof"]["state"], "unavailable")
        self.assertEqual(self.proof(status="requires_approval")["safe_proof"]["state"], "requires_approval")
        self.assertEqual(self.proof(alternative_executed=True, alternative_status="filtered", verification_level="safe_proof")["safe_proof"]["state"],
                         "executed_no_evidence")                                  # executed, but no evidence was stored

    def test_evidence_from_the_alternative_does_not_make_the_original_claim_verified(self):
        with tempfile.TemporaryDirectory() as tmp:
            obs = observation(1, outcome="policy_restricted", boundary_status="policy_restricted", evidence_sha256="ab" * 32, status_code=200,
                              safe_proof={"status": "selected", "alternative": "GET http://t/app/status", "alternative_executed": True,
                                          "verification_level": "safe_proof", "original_goal_achieved": False,
                                          "evidence_sufficient_for_original_claim": False, "limitations": ["impact not measured"]})
            make_run(Path(tmp), [obs])
            proof = policy_trace.build(Path(tmp))["items"][0]["safe_proof"]
        self.assertEqual(proof["state"], "executed_with_evidence")
        self.assertIs(proof["evidence_sufficient_for_original_claim"], False)
        self.assertIs(proof["original_goal_achieved"], False)
        self.assertEqual(proof["limitations"], ["impact not measured"])

    def test_the_original_is_restricted_with_its_reason_and_categories(self):
        item = self.proof()
        self.assertEqual((item["kind"], item["steps"]["request_sent"]), ("impact_blocked", False))
        self.assertEqual(item["safe_proof"]["original_denied_for"], ["data_integrity"])
        self.assertIn("a write to /app/records", item["safe_proof"]["impact_reason"])


class LiveRecords(unittest.TestCase):
    def test_live_worker_observations_are_classified_before_the_final_result_exists(self):
        live = observation(1, outcome="denied", boundary_status="denied", policy_ref="asset_scope",
                           policy_reason="outside the approved asset scope")
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = make_run(Path(tmp), finished=False)
            (run_dir / "worker-observations.jsonl").write_text(json.dumps(live) + "\n", encoding="utf-8")
            built = policy_trace.build(Path(tmp))
        self.assertFalse(built["finished"])
        self.assertEqual(built["counts"], {"scope_blocked": 1})
        self.assertEqual(built["items"][0]["source"], "worker_observations_live")
        self.assertIsNone(built["executed_actions"])

    def test_a_running_run_shows_its_approvals_and_says_refusals_are_not_recorded_yet(self):
        summary = json.dumps({"method": "POST", "origin": "http://t", "path": "/app/checkout"})
        with tempfile.TemporaryDirectory() as tmp:
            make_run(Path(tmp), finished=False, approvals=[(summary, "pending", "now", None, 1, "impact_require_approval"),
                                                            (summary, "approved", "now", "operator", 1, None)],
                     instructions=[("go to https://other.example", "rejected", "outside_scope: https://other.example"), ("ok", "applied", None)])
            built = policy_trace.build(Path(tmp))
        self.assertFalse(built["finished"])
        self.assertIsNone(built["executed_actions"])
        self.assertTrue(built["limits"]["refusals_recorded_at_run_end"])
        self.assertEqual(built["counts"], {"awaiting_approval": 1, "approval_decided": 1, "scope_instruction_refused": 1})
        waiting = next(i for i in built["items"] if i["kind"] == "awaiting_approval")
        self.assertTrue(waiting["human_only"])
        self.assertEqual((waiting["method"], waiting["target"]), ("POST", "http://t/app/checkout"))

    def test_a_run_without_task_data_says_so(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(policy_trace.build(Path(tmp)), {"available": False, "reason": "no_task_data"})


class Endpoint(unittest.TestCase):
    def test_the_endpoint_serves_it_and_a_run_edit_leaves_no_secret(self):
        app, restore = load_app(gate=False)
        self.addCleanup(restore)
        run_id = "1" * 32
        make_run(app.orchestrator.runs_dir / run_id, [observation(1, outcome="denied", boundary_status="denied", policy_ref="asset_scope")])
        with TestClient(app.app, base_url="http://localhost") as client:
            body = client.get(f"/api/runs/{run_id}/policy-trace").json()
        self.assertEqual(body["counts"], {"scope_blocked": 1})
        self.assertNotIn("provider_api_key", json.dumps(body))


class OrchestrationKeepsWhatTheAgentRecorded(unittest.TestCase):
    def test_the_boundary_decision_and_the_budget_ledger_reach_the_api(self):
        from console.backend.runs import orchestration_view
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = make_run(Path(tmp), [observation(1, outcome="denied", boundary_status="denied", policy_ref="asset_scope",
                                                       policy_reason="outside the approved asset scope", action_id="action-9", detail="d")])
            results = json.loads((run_dir / "worker-results.json").read_text(encoding="utf-8"))
            results["usage"] = {"total_tokens": 5498, "budget_state": {"configured": 12000, "used": 5498, "reserved": 0, "remaining": 6502, "exhausted": True}}
            (run_dir / "worker-results.json").write_text(json.dumps(results), encoding="utf-8")
            view = orchestration_view.build(Path(tmp))
        seen = view["observations"][0]
        self.assertEqual((seen["boundary_status"], seen["policy_ref"], seen["action_id"]), ("denied", "asset_scope", "action-9"))
        self.assertEqual(view["model_usage"]["budget_state"], {"configured": 12000, "used": 5498, "reserved": 0, "remaining": 6502, "exhausted": True})


if __name__ == "__main__":
    unittest.main()
