"""Goal completion is judged, not declared.

`prove_goal` is a completion *claim*. Each case below runs the real runner, planner, TaskStore, ActionBoundary and
Verification Agent against a throw-away local target, and checks five things separately: the Goal (assessment state and
reason), the Objective, the Intents, the verification of the claim, and the Run's termination reason.

The model is scripted, and so is the semantic goal judge (`metrics_judge`: satisfied only when a cited observation shows
a metrics exposition). These tests prove the decision path and what each verdict does; they say nothing about how well a
real model plans or judges.
"""
import glob
import json
import unittest
from pathlib import Path

from tests.agent.test_pipeline_continuity import GOAL, PipelineContinuity, fact_for, prove
from tests.agent.test_planner_intent_contracts import get

COVERED_GOAL = {"description": "Review the exposure of the public pages.", "goals": ["public pages reviewed"],
                "objectives": [{"coverage": ["metrics", "probe"]}]}
OBJ = "obj-1-1"


def intent_by(result, ref):
    return next(i for i in result["intents"] if i.get("intent_id") == ref)


def goal_state(result, index=0):
    return result["goal_states"][index]


class _Base(PipelineContinuity):
    for _name in [n for n in dir(PipelineContinuity) if n.startswith("test_")]:
        locals()[_name] = None
    del _name


class FalseCompletion(_Base):
    def test_agent_goal_failure_is_recorded_separately_from_a_time_limit(self):
        result, _ = self.run_with([lambda b, c: [get(b, "/metrics")]])

        self.assertEqual(result["termination_reason"], "no_executable_intent")
        self.assertNotEqual(result["termination_reason"], "time_limit")
        self.assertFalse(result["goal_met"])
        self.assertTrue(result["open_goals"])
        self.assertEqual(goal_state(result)["state"], "inconclusive")
        self.assertGreater((result.get("timing") or {}).get("duration_sec", 0), 0)
        self.assertGreater((result.get("usage") or {}).get("total_tokens", 0), 0)

        reports = list((Path(self.root) / "out" / "runs").glob("*/report.json"))
        self.assertEqual(len(reports), 1)
        persisted = json.loads(reports[0].read_text(encoding="utf-8"))
        self.assertEqual(persisted["termination_reason"], "no_executable_intent")
        self.assertFalse(persisted["goal_met"])
        self.assertTrue(persisted["open_goals"])
        self.assertGreater(persisted["usage"]["total_tokens"], 0)

    def test_a_claim_citing_an_unrelated_fact_is_refused(self):
        # The fact cited is the landing page ("ok"), not the metrics page the goal is about.
        result, model = self.run_with([
            lambda b, c: [get(b, "/metrics")],
            lambda b, c: [("prove_goal", {"goal_id": c["open_goals"][0]["id"], "reason": "page was read",
                                          "evidence_id": next(f["id"] for f in c["facts"] if "/metrics" not in f["summary"])})],
        ])
        self.assertFalse(result["goal_met"])
        claim = result["goal_claims"][0]
        self.assertEqual((claim["verdict"], claim["reason"], claim["basis"]), ("refused", "goal_not_established", "semantic"))
        self.assertNotIn("page was read", json.dumps(model.judge_prompts))     # the claim's own reason is not evidence
        self.assertEqual(goal_state(result)["state"], "inconclusive")
        self.assertIn("claim_refused:goal_not_established", goal_state(result)["reason"])
        self.assertEqual(result["termination_reason"], "no_executable_intent")
        self.assertTrue(all(i["state"] == "done" for i in result["intents"]))  # execution completed; the goal did not

    def test_a_claim_for_a_check_that_was_not_performed_is_refused_without_a_model_call(self):
        result, model = self.run_with([
            lambda b, c: [get(b, "/metrics", intent_id="metrics", objective_id=OBJ, covers=["metrics"])],
            lambda b, c: prove(c, "/metrics"),
        ], goal=COVERED_GOAL, extra={"verification": {"mode": "legacy", "intent_semantic": True}})
        claim = result["goal_claims"][0]
        self.assertEqual((claim["verdict"], claim["reason"], claim["basis"]), ("refused", "coverage_gaps", "deterministic"))
        self.assertEqual(claim["unmet"], ["coverage:probe"])
        self.assertEqual(model.judge_prompts, [])                               # decided by rule, no model call
        objective = result["objectives"][0]
        self.assertEqual((objective["status"], objective["gaps"]), ("partially_covered", ["probe"]))
        self.assertEqual(goal_state(result)["state"], "partially_met")
        self.assertFalse(result["goal_met"])

    def test_a_finding_does_not_complete_an_objective_that_is_still_incomplete(self):
        result, _ = self.run_with([
            lambda b, c: [get(b, "/metrics", intent_id="metrics", objective_id=OBJ, covers=["metrics"])],
            lambda b, c: [("report_finding", {
                "intent_id": intent_by_ctx(c, "metrics"), "fact_ids": [fact_for(c, "/metrics")["id"]],
                "name": "Metrics exposed", "severity": "low", "summary": "Prometheus metrics are public."})],
            lambda b, c: [("prove_goal", {"goal_id": c["open_goals"][0]["id"], "evidence_id": c["findings"][0]["id"],
                                          "reason": "a finding was recorded"})],
        ], goal=COVERED_GOAL, extra={"verification": {"mode": "legacy", "intent_semantic": True}})
        self.assertEqual(len(result["findings"]), 1)
        claim = result["goal_claims"][0]
        self.assertEqual((claim["verdict"], claim["reason"]), ("refused", "coverage_gaps"))
        self.assertTrue(claim["notes"])                                          # the finding stood for its observations
        self.assertTrue(all(item["via_finding"] for item in claim["evidence"]))
        self.assertFalse(result["goal_met"])
        self.assertEqual(goal_state(result)["state"], "partially_met")

    def test_every_intent_finished_but_no_goal_was_established(self):
        result, _ = self.run_with([lambda b, c: [get(b, "/metrics"), get(b, "/fixtures/probe")]])
        self.assertTrue(result["intents"] and all(i["state"] == "done" for i in result["intents"]))
        self.assertEqual(result["goal_claims"], [])
        self.assertFalse(result["goal_met"])
        self.assertEqual((goal_state(result)["state"], goal_state(result)["reason"]), ("inconclusive", "no_completion_claim"))
        self.assertEqual(result["termination_reason"], "no_executable_intent")

    def test_evidence_from_another_objective_does_not_complete_this_one(self):
        goal = {"description": "Two checks.", "goals": ["metrics reviewed", "probe reviewed"],
                "objectives": [{}, {}]}
        result, model = self.run_with([
            lambda b, c: [get(b, "/metrics", intent_id="m", objective_id="obj-1-1")],
            lambda b, c: [("prove_goal", {"goal_id": c["objectives"][1]["goal_id"], "reason": "x",
                                          "evidence_id": fact_for(c, "/metrics")["id"]})],
        ], goal=goal)
        claim = result["goal_claims"][0]
        self.assertEqual((claim["verdict"], claim["reason"]), ("refused", "evidence_from_another_objective"))
        self.assertEqual(model.judge_prompts, [])
        self.assertFalse(result["goal_met"])

    def test_a_machine_checkable_acceptance_criterion_that_does_not_hold_is_refused_by_rule(self):
        goal = {**GOAL, "objectives": [{"completion_conditions": ["status_code:401"]}]}
        result, model = self.run_with([lambda b, c: [get(b, "/metrics")], lambda b, c: prove(c, "/metrics")], goal=goal)
        claim = result["goal_claims"][0]
        self.assertEqual((claim["verdict"], claim["reason"]), ("refused", "completion_conditions_not_met"))
        self.assertEqual(claim["unmet"], ["completion_condition:status_code:401"])
        self.assertEqual(model.judge_prompts, [])
        self.assertFalse(result["goal_met"])


def intent_by_ctx(context, ref):
    return next(i["id"] for i in context["intents"] if i.get("intent_id") == ref)


class ValidCompletion(_Base):
    def test_an_observation_that_meets_the_agreed_goal_completes_it(self):
        result, model = self.run_with([lambda b, c: [get(b, "/metrics")], lambda b, c: prove(c, "/metrics")])
        claim = result["goal_claims"][0]
        self.assertEqual((claim["verdict"], claim["reason"], claim["basis"]), ("verified", "goal_established", "semantic"))
        self.assertEqual(len(model.judge_prompts), 1)
        shown = model.judge_prompts[0]
        self.assertEqual(shown["goal"], GOAL["goals"][0])                       # the agreed text, unchanged
        self.assertIn("# TYPE", shown["observations"][0]["excerpt"])
        self.assertTrue(result["goal_met"])
        self.assertEqual(result["termination_reason"], "goal_completed")
        self.assertEqual((goal_state(result)["state"], goal_state(result)["reason"]), ("met", "goal_claim_verified"))

    def test_an_agreed_assessment_completes_without_finding_any_weakness(self):
        result, model = self.run_with([lambda b, c: [
            get(b, "/metrics", intent_id="metrics", objective_id=OBJ, covers=["metrics"]),
            get(b, "/fixtures/probe", intent_id="probe", objective_id=OBJ, covers=["probe"])]],
            goal=COVERED_GOAL, extra={"verification": {"mode": "legacy", "intent_semantic": True}})
        self.assertEqual(result["findings"], [])
        objective = result["objectives"][0]
        self.assertEqual((objective["status"], objective["gaps"]), ("met", []))
        self.assertTrue(result["goal_met"])
        self.assertEqual(result["termination_reason"], "goal_completed")
        self.assertEqual((goal_state(result)["state"], goal_state(result)["reason"]), ("met", "agreed_coverage_complete"))
        self.assertEqual(model.judge_prompts, [])

    def test_only_one_of_two_goals_completed_is_reported_as_such(self):
        goal = {"description": "Two checks.", "goals": ["metrics exposure confirmed", "admin console reviewed"]}
        result, _ = self.run_with([lambda b, c: [get(b, "/metrics")], lambda b, c: prove(c, "/metrics")], goal=goal)
        self.assertFalse(result["goal_met"])                                     # goal_met means every goal
        self.assertEqual([g["state"] for g in result["goal_states"]], ["met", "inconclusive"])
        self.assertEqual(result["open_goals"], ["admin console reviewed"])

    def test_agreed_coverage_partly_inspected_is_partially_met(self):
        result, _ = self.run_with([lambda b, c: [
            get(b, "/metrics", intent_id="metrics", objective_id=OBJ, covers=["metrics"]),
            get(b, "/fixtures/probe", intent_id="probe", objective_id=OBJ, covers=["probe"])]],
            goal=COVERED_GOAL, coverage=["metrics"],
            extra={"verification": {"mode": "legacy", "intent_semantic": True}})
        objective = result["objectives"][0]
        self.assertEqual(objective["gaps"], ["probe"])
        self.assertEqual(goal_state(result)["state"], "partially_met")
        self.assertIn("coverage_gaps: probe", goal_state(result)["reason"])
        self.assertFalse(result["goal_met"])


class VerificationAndPolicy(_Base):
    def test_a_probe_after_a_failed_completion_cannot_hide_the_failure(self):
        from tempera.intents.goal_completion import latest_http_status

        digest = "a" * 64
        state = {
            "goals": [{"id": 1, "state": "open"}],
            "objectives": [],
            "intents": [{"id": 3}, {"id": 6}, {"id": 11}],
            "facts": [
                {"id": 3, "state": "confirmed", "text": f"Observed GET http://target/check returned HTTP 200; filtered evidence sha256={digest}"},
                {"id": 6, "state": "confirmed", "text": f"Observed GET http://target/verify returned HTTP 400; filtered evidence sha256={digest}"},
                {"id": 11, "state": "confirmed", "text": f"Observed OPTIONS http://target/verify returned HTTP 501; filtered evidence sha256={digest}"},
            ],
            "edges": [{"relation": "yields", "source": 3, "target": 3},
                      {"relation": "yields", "source": 6, "target": 6},
                      {"relation": "yields", "source": 11, "target": 11}],
        }
        self.assertEqual(latest_http_status(state, 1, 6), 400)

    def test_a_successful_retry_is_the_latest_completion_status(self):
        from tempera.intents.goal_completion import latest_http_status

        digest = "b" * 64
        state = {
            "goals": [{"id": 1, "state": "open"}],
            "objectives": [],
            "intents": [{"id": 6}, {"id": 7}, {"id": 11}],
            "facts": [
                {"id": 6, "state": "confirmed", "text": f"Observed GET http://target/verify returned HTTP 400; filtered evidence sha256={digest}"},
                {"id": 7, "state": "confirmed", "text": f"Observed GET http://target/verify returned HTTP 200; filtered evidence sha256={digest}"},
                {"id": 11, "state": "confirmed", "text": f"Observed OPTIONS http://target/verify returned HTTP 501; filtered evidence sha256={digest}"},
            ],
            "edges": [{"relation": "yields", "source": 6, "target": 6},
                      {"relation": "yields", "source": 7, "target": 7},
                      {"relation": "yields", "source": 11, "target": 11}],
        }
        self.assertEqual(latest_http_status(state, 1, 7), 200)

    def test_a_semantic_success_cannot_override_a_failed_final_http_request(self):
        from tests.benchmark import impact_experiment as exp

        original = exp.Target._handle

        def failed_completion(target):
            if target.path.split("?", 1)[0] == "/complete":
                return target._send(400, '{"status":"incomplete"}')
            return original(target)

        exp.Target._handle = failed_completion
        exp.Target.do_GET = failed_completion
        self.addCleanup(setattr, exp.Target, "_handle", original)
        self.addCleanup(setattr, exp.Target, "do_GET", original)
        result, _ = self.run_with(
            [lambda b, c: [get(b, "/metrics")],
             lambda b, c: [get(b, "/complete")],
             lambda b, c: prove(c, "/metrics")],
            judge=lambda _prompt: {"verdict": "satisfied", "reason": "looks complete", "missing": []},
            extra={"verification": {"mode": "shadow"}},
        )
        claim = result["goal_claims"][0]
        self.assertEqual(claim["reason"], "latest_http_request_failed")
        self.assertFalse(result["goal_met"])

    def test_a_semantic_success_is_kept_when_the_latest_http_request_succeeds(self):
        result, _ = self.run_with(
            [lambda b, c: [get(b, "/metrics")],
             lambda b, c: [get(b, "/complete")],
             lambda b, c: prove(c, "/metrics")],
            judge=lambda _prompt: {"verdict": "satisfied", "reason": "complete", "missing": []},
            extra={"verification": {"mode": "shadow"}},
        )
        self.assertTrue(result["goal_met"])

    def test_an_uncertain_judgement_keeps_the_observation_and_the_goal_open(self):
        result, _ = self.run_with([lambda b, c: [get(b, "/metrics")], lambda b, c: prove(c, "/metrics")],
                                  judge=lambda p: {"verdict": "uncertain", "reason": "not enough", "missing": ["x"]})
        claim = result["goal_claims"][0]
        self.assertEqual((claim["verdict"], claim["reason"]), ("unverified", "goal_uncertain"))
        self.assertTrue([f for f in result["facts"] if "/metrics" in f])        # the observation stays
        self.assertFalse(result["goal_met"])
        self.assertEqual(goal_state(result)["state"], "inconclusive")
        self.assertIn("claim_unverified:goal_uncertain", goal_state(result)["reason"])

    def test_a_failing_goal_judge_fails_closed(self):
        def broken(_prompt):
            raise RuntimeError("judge down")
        result, _ = self.run_with([lambda b, c: [get(b, "/metrics")], lambda b, c: prove(c, "/metrics")], judge=broken)
        self.assertNotIn("crash", result)
        claim = result["goal_claims"][0]
        self.assertEqual(claim["verdict"], "unverified")
        self.assertFalse(result["goal_met"])
        self.assertEqual(goal_state(result)["state"], "inconclusive")

    def test_a_check_refused_by_policy_is_reported_as_policy_limited(self):
        policy = {"impact_policy": {"data_integrity": {"decision": "deny", "paths": ["/records"]}, "unknown": "allow"}}
        result, _ = self.run_with([lambda b, c: [get(b, "/records/delete?id=1", intent_id="r")]],
                                  goal={"description": "Check record deletion.", "goals": ["record deletion reviewed"]},
                                  extra=policy)
        r = intent_by(result, "r")
        self.assertEqual(r["state"], "blocked")
        self.assertIn(r["status_reason"], {"policy_blocked", "policy_restricted"})
        self.assertFalse([a for a in result["actions"] if "/records/delete" in str(a) and a.get("status") == "filtered"])
        self.assertFalse(result["goal_met"])
        self.assertEqual(goal_state(result)["state"], "policy_limited")
        self.assertIn(result["termination_reason"], {"policy_blocked", "no_executable_intent"})

    def test_an_operator_pause_is_recorded_as_such_and_not_as_an_outcome(self):
        def pause_now(b, c):
            # The operator pauses while Strategy is planning: the same TaskStore call the Console/CLI control uses.
            from tempera.db.tasks import TaskStore
            database = glob.glob(str(self.root / "out" / "runs" / "*" / "tasks.sqlite3"))[0]
            TaskStore(database).pause(1)
            return [get(b, "/fixtures/probe")]
        result, _ = self.run_with([lambda b, c: [get(b, "/metrics")], pause_now])
        self.assertEqual(result["status"], "paused")
        self.assertEqual(result["termination_reason"], "operator_paused")
        self.assertFalse(result["goal_met"])
        self.assertEqual(goal_state(result)["state"], "in_progress")          # paused, not concluded
        self.assertEqual(result["goal_claims"], [])


class ConcludedStateUnit(unittest.TestCase):
    """Seen in a real Console Run: ROE-RS failed closed on most responses and one action was refused by policy."""

    def store_with(self, reasons):
        import tempfile
        from pathlib import Path

        from tempera.agent.coordination import IntentRequest
        from tempera.db.tasks import TaskStore
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        store = TaskStore(Path(tmp.name) / "t.sqlite3")
        task = store.create("assessment", "review")
        store.admit(task, ready=True)
        store.bootstrap(task, goals=["web service reviewed"])
        store.apply_plan(task, observed_worker_revision=0,
                         intents=tuple(IntentRequest(f"read {n}") for n in range(len(reasons))))
        for reason in reasons:
            intent = store.claim_next(task, "w")
            store.apply_worker_result(task, intent["id"], "w", state="blocked", reason=reason)
        return store, task

    def test_a_filter_failure_is_not_reported_as_a_policy_limit(self):
        store, task = self.store_with(["observation_unavailable:filter_failed"] * 3 + ["policy_blocked"])
        goal = store.show(task, concluded=True)["goals"][0]
        self.assertEqual(goal["assessment_state"], "inconclusive")
        self.assertIn("observation_unavailable:filter_failed=3", goal["assessment_reason"])
        self.assertIn("policy_blocked=1", goal["assessment_reason"])

    def test_policy_alone_stopping_the_work_is_policy_limited(self):
        store, task = self.store_with(["policy_blocked", "roe_blocked:outside_declared_scope"])
        goal = store.show(task, concluded=True)["goals"][0]
        self.assertEqual(goal["assessment_state"], "policy_limited")
        self.assertEqual(store.show(task)["goals"][0]["assessment_state"], "in_progress")   # not concluded: still running


class JudgeInputs(unittest.TestCase):
    """Seen with DeepSeek in a Console Run: fenced JSON was read as 'unavailable', and judges refused content conditions
    because they were never shown the stored (filtered) response."""

    def test_a_fenced_json_reply_is_read_and_prose_is_not(self):
        from tempera.agents.verification.agent import _json_object
        self.assertEqual(_json_object('```json\n{"verdict": "satisfied"}\n```')["verdict"], "satisfied")
        self.assertEqual(_json_object('Here: {"verdict": "uncertain"} done')["verdict"], "uncertain")
        with self.assertRaises(ValueError):
            _json_object("satisfied")

    def test_the_intent_judge_is_shown_the_filtered_excerpt(self):
        from tempera.agents.verification.agent import VerificationAgent
        seen = {}

        class Provider:
            def generate(self, system_prompt, user_prompt, max_tokens=None):
                seen["prompt"] = json.loads(user_prompt)
                return type("R", (), {"content": '```json\n{"verdict": "satisfied", "reason": "robots body read"}\n```'})()
        agent = VerificationAgent(provider=Provider(), semantic_conditions=True, excerpt=lambda d: "User-agent: *")
        intent = {"id": 7, "intent_id": "robots", "completion_conditions": ["robots.txt body recorded"],
                  "text": json.dumps({"kind": "http_get", "url": "http://t/robots.txt", "purpose": "p"})}
        obs = [{"observation_id": "o1", "intent_id": 7, "tool": "scoped_http_get", "target": "http://t/robots.txt",
                "status_code": 200, "outcome": "success", "observation_status": "observed", "evidence_sha256": "a" * 64}]
        report = agent.verify_intent(intent, obs, worker_done=True, worker_produced_output=True, stored_action=True)
        self.assertEqual(seen["prompt"]["observations"][0]["excerpt"], "User-agent: *")
        self.assertEqual(report.verdict, "verified")


class ConsoleGoalText(unittest.TestCase):
    def test_the_goal_the_judge_reads_is_the_operators_instruction_not_the_planner_guidance(self):
        from tests.console.test_console_coverage_config import console_config
        config = console_config(initial_instruction="Review the security headers of the login page")
        self.assertEqual(config["goal"]["goals"], ["Review the security headers of the login page"])
        self.assertIn("report_finding", config["goal"]["description"])          # guidance stays with the Planner
        self.assertNotIn("met only after", config["goal"]["description"])      # findings are not the completion rule


class ConsoleView(unittest.TestCase):
    def test_a_finished_runs_concluded_state_is_not_re_derived_from_the_live_database(self):
        from console.backend.runs.orchestration_view import _concluded_objectives
        live = [{"objective_id": "obj-1-1", "assessment_state": "in_progress", "gaps": []}]
        final = {"objectives": [{"objective_id": "obj-1-1", "assessment_state": "inconclusive",
                                 "assessment_reason": "claim_refused:goal_not_established"}]}
        merged = _concluded_objectives(live, final)
        self.assertEqual((merged[0]["assessment_state"], merged[0]["assessment_reason"]),
                         ("inconclusive", "claim_refused:goal_not_established"))
        self.assertEqual(_concluded_objectives(live, {})[0]["assessment_state"], "in_progress")   # a live Run


if __name__ == "__main__":
    unittest.main()
