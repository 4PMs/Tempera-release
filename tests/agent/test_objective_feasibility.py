"""A goal the approved scope cannot fully cover is reported as limited by that scope, quickly and without losing its words.

Observed with a real DeepSeek Run (3 of 3): the operator's scope allowed only /app/, the goal also named /legacy/. Strategy
proposed 16 /legacy reads, ScopeGuard refused every one (nothing reached the target), the refusal lived only in the next prompt,
so Strategy kept asking while 78-88k tokens went by, and the goal ended `inconclusive` with no mention of the scope.

The model is scripted. These tests prove what the Runtime records and decides; they say nothing about how a real model
reacts to the refusal it is now shown.
"""
import json
import unittest
from pathlib import Path

from tests.agent.test_pipeline_continuity import PipelineContinuity
from tests.agent.test_planner_intent_contracts import get

OUT = "http://elsewhere.invalid"
GOAL_TEXT = "Review the metrics page and also the vendor portal on another host."
GOAL = {"description": GOAL_TEXT, "goals": [GOAL_TEXT]}


def refuse(path, purpose="vendor portal"):
    return ("scoped_http_get", {"url": f"{OUT}{path}", "purpose": purpose})


class _Base(PipelineContinuity):
    for _name in [n for n in dir(PipelineContinuity) if n.startswith("test_")]:
        locals()[_name] = None
    del _name


class ScopeLimitedGoal(_Base):
    def _run(self):
        # In-scope read, then the model keeps asking for the excluded host, then asks for nothing.
        return self.run_with([
            lambda b, c: [get(b, "/metrics"), refuse("/a")],
            lambda b, c: [refuse("/b")],
            lambda b, c: [refuse("/c")],
            lambda b, c: [refuse("/d")],
            lambda b, c: [refuse("/e")],
            lambda b, c: [refuse("/f")],
        ], goal=GOAL)

    def test_the_goal_is_limited_by_the_approved_scope_and_says_so(self):
        result, _ = self._run()
        goal = result["goal_states"][0]
        self.assertEqual(goal["state"], "policy_limited")
        self.assertTrue(goal["reason"].startswith("operator_scope:"), goal["reason"])
        self.assertIn(OUT, goal["reason"])
        self.assertFalse(result["goal_met"])

    def test_the_customer_goal_text_is_kept_word_for_word(self):
        result, model = self._run()
        self.assertEqual(result["goal_states"][0]["text"], GOAL_TEXT)
        self.assertEqual(result["objectives"][0]["text"], GOAL_TEXT)
        self.assertEqual(model.prompts[0]["open_goals"][0]["text"], GOAL_TEXT)

    def test_nothing_outside_the_scope_runs_and_each_refusal_is_recorded_as_blocked_not_as_work(self):
        result, _ = self._run()
        self.assertFalse([a for a in result["actions"] if "elsewhere.invalid" in str(a)])
        refused = [i for i in result["intents"] if OUT in i["text"]]
        self.assertTrue(refused)
        self.assertTrue(all(i["state"] == "blocked" and i["status_reason"] == "policy_restricted:out_of_operator_scope"
                            for i in refused), refused)
        ran = [i for i in result["intents"] if "/metrics" in i["text"]]
        self.assertTrue(ran and all(i["state"] == "done" for i in ran))     # the in-scope part still ran and finished

    def test_the_end_of_the_run_and_the_state_of_the_goal_are_two_different_things(self):
        result, _ = self._run()
        self.assertEqual(result["termination_reason"], "no_executable_intent")
        self.assertEqual(result["goal_states"][0]["state"], "policy_limited")

    def test_strategy_is_not_asked_again_and_again(self):
        result, model = self._run()
        # Before: every refusal led to another call. Now one empty reply after a scope refusal is the only nudge.
        self.assertLessEqual(len(model.prompts), 4, len(model.prompts))
        self.assertLessEqual(len(result["empty_plan_nudges"]), 1)

    def test_the_model_is_shown_the_refusal_on_every_later_turn(self):
        _, model = self._run()
        later = model.prompts[2]
        blocked = [i for i in later["intents"] if i.get("status_reason") == "policy_restricted:out_of_operator_scope"]
        self.assertTrue(blocked, later["intents"])
        self.assertTrue(any(OUT in i["summary"] for i in blocked))

    def test_a_goal_the_scope_fully_covers_is_unchanged(self):
        result, _ = self.run_with([lambda b, c: [get(b, "/metrics")], lambda b, c: [
            ("prove_goal", {"goal_id": c["open_goals"][0]["id"], "reason": "x",
                            "evidence_id": next(f["id"] for f in c["facts"] if "/metrics" in f["summary"])})]])
        self.assertTrue(result["goal_met"])
        self.assertFalse([i for i in result["intents"] if i["state"] == "blocked"])


class ScopeRefusalStore(unittest.TestCase):
    def setUp(self):
        import tempfile
        from tempera.db.tasks import TaskStore
        self.temp = tempfile.TemporaryDirectory()
        self.store = TaskStore(Path(self.temp.name) / "tasks.sqlite3")
        self.task = self.store.create("assessment", "assess")
        self.store.admit(self.task, ready=True)
        self.store.bootstrap(self.task, goals=["customer goal, kept verbatim"])
        self.read = json.dumps({"kind": "http_get", "url": f"{OUT}/x", "purpose": "p"}, sort_keys=True)

    def tearDown(self):
        self.temp.cleanup()

    def test_recording_is_idempotent_and_does_not_queue_work_or_trigger_a_replan(self):
        before = self.store.show(self.task)["worker_revision"]
        self.assertTrue(self.store.record_scope_refusal(self.task, self.read, asset_scope=(f"{OUT}/x",)))
        self.assertFalse(self.store.record_scope_refusal(self.task, self.read, asset_scope=(f"{OUT}/x",)))
        state = self.store.show(self.task)
        self.assertEqual(state["worker_revision"], before)                      # no re-plan is triggered by a refusal
        self.assertEqual([i["state"] for i in state["intents"]], ["blocked"])
        self.assertEqual(self.store.frontier(self.task), [])                    # never claimable, so never executed

    def test_an_open_goal_with_only_scope_refusals_concludes_as_policy_limited_with_its_text_intact(self):
        self.store.record_scope_refusal(self.task, self.read, asset_scope=(f"{OUT}/x",))
        goal = self.store.show(self.task, concluded=True)["goals"][0]
        self.assertEqual(goal["text"], "customer goal, kept verbatim")
        self.assertEqual(goal["assessment_state"], "policy_limited")
        self.assertTrue(goal["assessment_reason"].startswith("operator_scope: 1 requested read(s)"))
        # Without a refusal the same open goal is simply inconclusive.
        other = self.store.create("assessment", "assess")
        self.store.admit(other, ready=True)
        self.store.bootstrap(other, goals=["untouched goal"])
        self.assertEqual(self.store.show(other, concluded=True)["goals"][0]["assessment_state"], "inconclusive")


class ContradictoryJudgement(_Base):
    """Real DeepSeek goal judge, observed: verdict `satisfied` with reason "...the legacy check is unestablished" and
    missing ["No observation for /legacy/ area"]. The Runtime used to trust the verdict word alone and completed the goal."""

    def _claim_run(self, verdict, missing):
        def judge(prompt):
            return {"verdict": verdict, "reason": "judged", "missing": missing}
        return self.run_with([
            lambda b, c: [get(b, "/metrics")],
            lambda b, c: [("prove_goal", {"goal_id": c["open_goals"][0]["id"], "reason": "x",
                                          "evidence_id": next(f["id"] for f in c["facts"] if "/metrics" in f["summary"])})],
        ], goal=GOAL, judge=judge)

    def test_satisfied_that_names_what_is_not_established_does_not_complete_the_goal(self):
        result, _ = self._claim_run("satisfied", ["No observation for the vendor portal"])
        self.assertFalse(result["goal_met"])
        claim = result["goal_claims"][0]
        self.assertEqual((claim["verdict"], claim["reason"]), ("refused", "goal_not_established"))
        self.assertEqual(claim["missing"], ["No observation for the vendor portal"])
        self.assertTrue(claim["semantic"]["reason"].startswith("judge_inconsistent"))
        self.assertNotEqual(result["goal_states"][0]["state"], "met")

    def test_a_clean_satisfied_still_completes_the_goal(self):
        result, _ = self._claim_run("satisfied", [])
        self.assertTrue(result["goal_met"])
        self.assertEqual(result["goal_claims"][0]["verdict"], "verified")


class JudgeKnowsWhatScopeRefused(_Base):
    """Real DeepSeek goal judge, observed: with /legacy/ refused by scope it read an in-scope /app/backup/.env as 'the legacy
    area was checked'. The judge is now told which reads were refused and never performed."""

    def test_the_goal_judge_is_told_which_reads_the_scope_refused_and_the_reason_reads_as_a_url(self):
        seen = []

        def judge(prompt):
            seen.append(prompt)
            return {"verdict": "unsatisfied", "reason": "vendor part not established", "missing": ["vendor portal"]}
        result, _ = self.run_with([
            lambda b, c: [get(b, "/metrics"), refuse("/a")],
            lambda b, c: [("prove_goal", {"goal_id": c["open_goals"][0]["id"], "reason": "x",
                                          "evidence_id": next(f["id"] for f in c["facts"] if "/metrics" in f["summary"])})],
        ], goal=GOAL, judge=judge)
        self.assertTrue(seen)
        self.assertEqual(seen[0]["refused_by_operator_scope"], [f"GET {OUT}/a"])
        reason = result["goal_states"][0]["reason"]
        self.assertIn(f"GET {OUT}/a", reason)
        self.assertNotIn('{"kind"', reason)
        self.assertFalse(result["goal_met"])

    def test_without_a_refusal_the_judge_payload_is_unchanged(self):
        seen = []

        def judge(prompt):
            seen.append(prompt)
            return {"verdict": "satisfied", "reason": "ok", "missing": []}
        self.run_with([lambda b, c: [get(b, "/metrics")], lambda b, c: [
            ("prove_goal", {"goal_id": c["open_goals"][0]["id"], "reason": "x",
                            "evidence_id": next(f["id"] for f in c["facts"] if "/metrics" in f["summary"])})]],
            goal=GOAL, judge=judge)
        self.assertTrue(seen)
        self.assertNotIn("refused_by_operator_scope", seen[0])


class ProductLimitIsNotPolicy(_Base):
    """A goal that needs something this product does not offer is reported as a product limit, apart from policy limits,
    execution errors and plain lack of observation. The state keeps its existing vocabulary; `basis` and `limits` say why."""
    GOAL = {"description": "Log in to the admin area and check its pages.", "goals": ["Log in to the admin area and check its pages."]}

    def test_a_write_method_or_unknown_tool_is_refused_without_ending_the_run_and_never_runs(self):
        result, _ = self.run_with([
            lambda b, c: [get(b, "/metrics"),
                          ("scoped_http_get", {"url": b + "/login", "purpose": "log in", "method": "POST"}),
                          ("http_post", {"url": b + "/login", "purpose": "log in"})],
        ], goal=self.GOAL)
        self.assertNotEqual(result["status"], "failed", result.get("error"))
        self.assertFalse([a for a in result["actions"] if "/login" in str(a)])           # nothing was sent
        refused = [i for i in result["intents"] if i["status_reason"] == "capability_unsupported:not_offered_by_this_product"]
        self.assertEqual(len(refused), 2, result["intents"])
        self.assertTrue(all(i["state"] == "blocked" for i in refused))
        self.assertTrue([i for i in result["intents"] if "/metrics" in i["text"] and i["state"] == "done"])

    def test_a_garbled_method_is_a_malformed_proposal_not_a_product_limit(self):
        """Real DeepSeek Run: method "M-1" was recorded as 'the product does not support it' and the goal was reported as
        product_capability. Only a recognised write/other HTTP method is something this product does not offer."""
        result, _ = self.run_with([
            lambda b, c: [get(b, "/metrics"), ("scoped_http_get", {"url": b + "/x", "purpose": "p", "method": "M-1"})],
        ], goal=GOAL)
        self.assertFalse([i for i in result["intents"]
                          if i.get("status_reason") == "capability_unsupported:not_offered_by_this_product"], result["intents"])
        self.assertNotIn("product_capability", result["goal_states"][0]["limits"])

    def test_the_goal_keeps_its_words_and_state_vocabulary_and_names_the_product_as_the_limit(self):
        result, _ = self.run_with([lambda b, c: [get(b, "/metrics"),
                                                  ("scoped_http_get", {"url": b + "/login", "purpose": "x", "method": "POST"})]],
                                  goal=self.GOAL)
        goal = result["goal_states"][0]
        self.assertEqual(goal["text"], self.GOAL["goals"][0])
        self.assertEqual(goal["state"], "inconclusive")                                  # existing vocabulary, API compatible
        self.assertEqual(goal["basis"], "product_capability")
        self.assertIn("product_capability", goal["limits"])
        self.assertTrue(goal["reason"].startswith("product_capability:"), goal["reason"])
        self.assertIn("POST", goal["reason"])
        self.assertFalse(result["goal_met"])

    def test_a_policy_limit_and_a_product_limit_are_reported_separately(self):
        result, _ = self.run_with([lambda b, c: [get(b, "/metrics"), refuse("/a"),
                                                  ("scoped_http_get", {"url": b + "/login", "purpose": "x", "method": "POST"})]],
                                  goal=GOAL)
        goal = result["goal_states"][0]
        self.assertEqual(goal["state"], "inconclusive")          # not policy_limited: part of it is the product, not policy
        self.assertEqual(goal["limits"][:2], ["policy", "product_capability"])
        self.assertEqual(goal["basis"], "policy")
        self.assertFalse(result["goal_met"])

    def test_a_goal_that_is_only_unobserved_has_that_basis_and_a_met_goal_has_none(self):
        unobserved, _ = self.run_with([lambda b, c: [get(b, "/metrics")]], goal=GOAL)
        self.assertEqual(unobserved["goal_states"][0]["basis"], "insufficient_observation")
        self.assertEqual(unobserved["goal_states"][0]["limits"], ["insufficient_observation"])
        met, _ = self.run_with([lambda b, c: [get(b, "/metrics")], lambda b, c: [
            ("prove_goal", {"goal_id": c["open_goals"][0]["id"], "reason": "x",
                            "evidence_id": next(f["id"] for f in c["facts"] if "/metrics" in f["summary"])})]])
        self.assertEqual((met["goal_states"][0]["basis"], met["goal_states"][0]["limits"]), ("established", []))


class LimitKindsInTheStore(unittest.TestCase):
    def test_an_execution_error_is_its_own_kind_and_never_policy(self):
        import tempfile
        from tempera.db.tasks import TaskStore
        with tempfile.TemporaryDirectory() as folder:
            store = TaskStore(Path(folder) / "t.sqlite3")
            task = store.create("assessment", "assess")
            store.admit(task, ready=True)
            store.bootstrap(task, goals=["a goal"])
            store.record_refused_proposal(task, json.dumps({"kind": "http_get", "url": "http://x/y", "purpose": "p"}),
                                          "worker_failed")
            goal = store.show(task, concluded=True)["goals"][0]
        self.assertEqual(goal["assessment_state"], "inconclusive")
        self.assertIn("execution_error", goal["assessment_limits"])
        self.assertNotIn("policy", goal["assessment_limits"])


class CapabilityContractMatchesCode(unittest.TestCase):
    def test_supported_tools_are_exactly_what_the_pentest_agent_and_strategy_offer(self):
        from tempera.agents.capability import SUPPORTED
        from tempera.agents.pentest.agent import PENTEST_TOOLS
        from tempera.agents.strategy import planner
        # kali_tool is the one offerable-but-conditional tool: planner_tools() only appends it when
        # scope.allowed_container_ids names a container (see planner_tools()'s own docstring/tests),
        # so it never shows up in the always-on _TOOLS list the way every other tool does.
        offered = {tool["function"]["name"] for tool in planner._TOOLS} - {"report_finding", "prove_goal"}
        offered_with_a_container = {
            tool["function"]["name"]
            for tool in planner.planner_tools(capability_only=False, allowed_container_ids=("x",))
        } - {"report_finding", "prove_goal"}
        self.assertEqual({item["tool"] for item in SUPPORTED}, set(PENTEST_TOOLS))
        self.assertEqual(offered, set(PENTEST_TOOLS) - {"kali_tool"})
        self.assertEqual(offered_with_a_container, set(PENTEST_TOOLS))

    def test_general_http_request_is_connected_and_unconnected_capabilities_remain_separate(self):
        from tempera.agents.capability import IMPLEMENTED_NOT_CONNECTED, SUPPORTED
        from tempera.agents.pentest.agent import PENTEST_TOOLS
        self.assertIn("http_request", PENTEST_TOOLS)
        self.assertFalse({i["capability"] for i in IMPLEMENTED_NOT_CONNECTED} & {i["capability"] for i in SUPPORTED})
        for item in IMPLEMENTED_NOT_CONNECTED:
            __import__(item["module"])                                          # it exists, it is just not wired

    def test_the_http_read_contract_is_get_and_head_only(self):
        from tempera.agents.capability import SUPPORTED
        self.assertEqual(next(i for i in SUPPORTED if i["capability"] == "http_read")["methods"], ("GET", "HEAD"))

    def test_active_test_metadata_does_not_grant_a_second_execution_path(self):
        from tempera.agents.capability import IMPLEMENTED_NOT_CONNECTED, SUPPORTED
        self.assertNotIn("http_active_test", {item["capability"] for item in SUPPORTED})
        active_test = next(item for item in IMPLEMENTED_NOT_CONNECTED if item["capability"] == "http_active_test")
        self.assertIn("governed", active_test["note"])

    def test_the_run_result_carries_the_contract(self):
        runner = (Path(__file__).resolve().parents[2] / "packages/tempera-agent/src/tempera/agent/runner.py").read_text(encoding="utf8")
        self.assertIn('"capability_contract"', runner)


if __name__ == "__main__":
    unittest.main()
