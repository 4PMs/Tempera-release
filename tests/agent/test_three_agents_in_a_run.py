"""Strategy, Pentest and Verification roles plus the adaptive orchestrator, through the real runner.

The model is scripted (these tests prove the wiring, not model quality) and the target is a local throw-away
server. Nothing here says anything about how a real model behaves.
"""
import json
import unittest
from datetime import datetime
from types import SimpleNamespace

from tests.agent.test_planner_intent_contracts import PlannerContracts, Scripted, contracts, get


class _Quiet(PlannerContracts):
    for _name in [n for n in dir(PlannerContracts) if n.startswith("test_")]:
        locals()[_name] = None
    del _name


class Recording(Scripted):
    """Scripted planner that also answers the Verification Agent's prompt and keeps what the planner was shown."""

    def __init__(self, turns, verdict=None):
        super().__init__(turns)
        self.prompts, self.verdict, self.verification_calls = [], verdict, 0

    def generate(self, system_prompt, user_prompt, max_tokens=None, tools=None, **kw):
        if "coverage items" in system_prompt:     # the judge of which claimed Coverage items were inspected: always yes here
            self.coverage_calls = getattr(self, "coverage_calls", 0) + 1
            items = json.loads(user_prompt)["items"]
            return SimpleNamespace(provider="scripted", model=self.model, tool_calls=(), finish_reason="stop", raw_response=None,
                                   content=json.dumps({i: {"verdict": "satisfied", "reason": "inspected"} for i in items}),
                                   usage={"prompt_tokens": 7, "completion_tokens": 3})
        if "independent verification agent" in system_prompt:
            self.verification_calls += 1
            body = json.dumps(self.verdict or {"verdict": "satisfied", "reason": "page was fetched", "missing": []})
            return SimpleNamespace(provider="scripted", model=self.model, content=body, tool_calls=(),
                                   finish_reason="stop", raw_response=None,
                                   usage={"prompt_tokens": 7, "completion_tokens": 3})
        if any(t.get("function", {}).get("name") == "scoped_http_get" for t in (tools or ())):
            self.prompts.append(json.loads(user_prompt))
        return super().generate(system_prompt, user_prompt, max_tokens=max_tokens, tools=tools, **kw)


GOAL = {"description": "Map the public pages.", "goals": ["public pages mapped"],
        "objectives": [{"coverage": ["metrics", "probe"]}]}


class ThreeAgents(_Quiet):
    def scenario(self, make_turns, *, runtime=None, extra=None, model=None):
        """A Run that names Coverage has the independent judge on, as the Console now configures it; tests that want it off say so."""
        extra = dict(extra or {})
        extra.setdefault("verification", {"mode": "legacy", "intent_semantic": True})
        return super().scenario(make_turns, runtime=runtime, extra=extra, model=model)

    # ---- roles ---------------------------------------------------------------------------------------------------
    def test_each_role_runs_and_is_reported_separately(self):
        result, provider = self._objective_run(("metrics", "probe"))
        self.assertEqual(result["agent_roles"]["pentest"], "PentestAgent")
        judged = [j for j in result["completion_judgements"] if j.get("intent_ref") in {"metrics", "probe"}]
        self.assertEqual(len(judged), 2)
        self.assertTrue(all(j["agent"] == "verification" for j in result["completion_judgements"]))
        self.assertTrue(all(j["verdict"] == "verified" and j["evidence_refs"] for j in judged))
        self.assertIn("verification read stored observations only; it did not contact the target",
                      judged[0]["verification_limits"])
        self.assertEqual(provider.verification_calls, 0)             # deterministic conditions: no condition is sent to a model
        self.assertIn("strategy", result["usage"]["by_role"])
        # the only Verification calls are the judge of the Coverage the two intents claimed, one call each
        self.assertEqual(result["usage"]["by_role"]["verification"]["calls"], provider.coverage_calls)
        self.assertEqual(provider.coverage_calls, 2)

    def test_verification_agent_holds_no_way_to_reach_the_target(self):
        from tempera.agents.verification import VerificationAgent
        names = set(vars(VerificationAgent(provider=None)))
        self.assertFalse({"dispatcher", "boundary", "transport", "scope", "store"} & names)

    def _objective_run(self, covered, *, runtime=None, goal=None, verdict=None, conditions=None, judged=True):
        def turns(base):
            task_objective = "obj-1-1"
            return [[get(base, "/" + ("metrics" if item == "metrics" else "fixtures/probe"),
                         intent_id=item, objective_id=task_objective, covers=[item],
                         **({"completion_conditions": conditions} if conditions else {}))
                     for item in covered]]
        provider = {}

        def make(base):
            provider["p"] = Recording(turns(base), verdict)
            return provider["p"]
        result = self.scenario(None, runtime=runtime, extra={"goal": goal or GOAL, "verification": {
            "mode": "legacy", "intent_semantic": judged}}, model=make)
        self.assertNotIn("crash", result, result.get("crash"))
        return result, provider["p"]

    # ---- objective ledger ----------------------------------------------------------------------------------------
    def test_objective_is_met_only_when_every_required_item_is_covered_with_verified_evidence(self):
        result, _ = self._objective_run(("metrics", "probe"))
        objective = result["objectives"][0]
        self.assertEqual((objective["status"], objective["gaps"]), ("met", []))
        self.assertTrue(objective["evidence_refs"])
        self.assertTrue(all(item["evidence_refs"] and item["intent_id"] for item in objective["coverage"]))
        self.assertTrue(result["goal_met"])
        self.assertEqual(result["termination_reason"], "goal_completed")

    def test_finishing_one_intent_does_not_meet_the_objective(self):
        result, _ = self._objective_run(("metrics",))
        objective = result["objectives"][0]
        self.assertEqual((objective["status"], objective["gaps"]), ("partially_covered", ["probe"]))
        self.assertFalse(result["goal_met"])
        self.assertEqual(result["open_goals"], ["public pages mapped"])

    def test_strategy_context_shows_the_coverage_gap_it_still_has_to_close(self):
        result, provider = self._objective_run(("metrics",))
        later = [p for p in provider.prompts if p.get("objectives") and p["objectives"][0]["coverage_gaps"] == ["probe"]]
        self.assertTrue(later, "the re-plan after the first intent should list `probe` as a gap")

    # ---- scheduling ----------------------------------------------------------------------------------------------
    def test_assignment_is_chosen_by_code_and_the_reason_is_recorded(self):
        def make(base):
            return Recording([[
                get(base, "/fixtures/probe", intent_id="plain"),
                get(base, "/metrics", intent_id="gap", objective_id="obj-1-1", covers=["metrics", "probe"]),
            ]])
        result = self.scenario(None, runtime={"worker_count": 1}, extra={"goal": GOAL}, model=make)
        order = [d["detail"] for d in result["scheduling"]]
        ids = [d["intent_id"] for d in order]
        self.assertEqual(ids[1], "gap")                              # planned second, assigned first
        self.assertNotIn("plain", ids)                               # the objective was met before it was needed
        chosen = order[ids.index("gap")]
        self.assertIn("coverage_gain=2", chosen["score"]["rationale"])
        self.assertEqual(len(chosen["considered"]), 2)

    def test_intents_sharing_a_resource_never_overlap_in_time(self):
        def make(base):
            return Recording([[
                get(base, "/metrics", intent_id="a", resource_constraints=["session:admin"]),
                get(base, "/fixtures/probe", intent_id="b", resource_constraints=["session:admin"]),
            ]])
        result = self.scenario(None, runtime={"worker_count": 2}, extra={"goal": GOAL}, model=make)
        spans = [s for s in result["worker_spans"] if s["intent_id"] in {"a", "b"}]
        self.assertEqual(len(spans), 2)
        a, b = sorted(spans, key=lambda s: s["started_at"])
        self.assertLessEqual(datetime.fromisoformat(a["ended_at"]), datetime.fromisoformat(b["started_at"]))
        self.assertEqual(result["resource_leases"], [])

    # ---- identifiers ---------------------------------------------------------------------------------------------
    def test_identifiers_resolve_by_reference_across_the_run(self):
        result, _ = self._objective_run(("metrics", "probe"))
        by_intent = {o["intent_ref"]: o for o in result["worker_observations"]}
        observation = by_intent["metrics"]
        self.assertEqual(observation["objective_id"], "obj-1-1")
        self.assertEqual(observation["attempt_id"], "metrics#a1")
        self.assertTrue(observation["worker_id"].startswith("worker-1"))
        self.assertTrue(observation["run_id"])
        self.assertTrue(observation["action_id"])
        self.assertEqual(len(observation["evidence_sha256"]), 64)
        judgement = next(j for j in result["completion_judgements"] if j["intent_ref"] == "metrics")
        self.assertEqual(judgement["objective_id"], "obj-1-1")
        self.assertIn(observation["evidence_sha256"], judgement["evidence_refs"])
        objective = result["objectives"][0]
        self.assertIn(observation["evidence_sha256"], objective["evidence_refs"])
        self.assertTrue({"metrics", "probe"} <= set(objective["intents"]))

    # ---- verification feedback -----------------------------------------------------------------------------------
    def test_a_refusal_reaches_the_strategy_agent_with_what_is_missing(self):
        def make(base):
            return Recording([
                [get(base, "/metrics", intent_id="m", objective_id="obj-1-1", covers=["metrics"],
                     completion_conditions=["status_code:404"])],
                [get(base, "/fixtures/probe", intent_id="p", objective_id="obj-1-1", covers=["probe"])],
            ])
        holder = {}

        def model(base):
            holder["p"] = make(base)
            return holder["p"]
        result = self.scenario(None, extra={"goal": GOAL}, model=model)
        feedback = [p["verification_feedback"] for p in holder["p"].prompts if p.get("verification_feedback")]
        self.assertTrue(feedback, "Strategy was never told why the intent was refused")
        self.assertEqual(feedback[0][0]["verdict"], "refused")
        self.assertIn("completion_condition:status_code:404", feedback[0][0]["missing_evidence"])
        self.assertTrue(feedback[0][0]["verification_limits"])
        rows, _ = contracts(self.root)
        self.assertTrue({"m", "p"} <= {r["intent_id"] for r in rows})
        m = next(i for i in result["intents"] if i.get("intent_id") == "m")
        self.assertEqual(m["state"], "blocked")
        self.assertEqual(result["objectives"][0]["gaps"], ["metrics"])   # a refused intent covers nothing

    def test_free_text_condition_uses_a_model_only_when_semantic_checking_is_on(self):
        text = ["the page lists service metrics"]
        result, provider = self._objective_run(("metrics",), conditions=text, judged=False)
        self.assertEqual(provider.verification_calls, 0)
        result, provider = self._objective_run(
            ("metrics",), conditions=text, goal=GOAL, judged=False,
            verdict={"verdict": "satisfied", "reason": "metrics text present", "missing": []})
        self.assertEqual(provider.verification_calls, 0)             # still off: not enabled in config

    def test_without_the_judge_coverage_is_only_observed_and_the_objective_is_never_called_met(self):
        result, provider = self._objective_run(("metrics", "probe"), judged=False)
        objective = result["objectives"][0]
        self.assertEqual({item["state"] for item in objective["coverage"]}, {"observed"})
        self.assertNotEqual(objective["status"], "met")
        self.assertEqual(sorted(objective["gaps"]), ["metrics", "probe"])
        self.assertFalse(result["goal_met"])
        self.assertEqual(getattr(provider, "coverage_calls", 0), 0)

    def test_semantic_verification_is_metered_in_the_shared_run_budget(self):
        text = ["the page lists service metrics"]
        result = self.scenario(
            None, extra={"goal": GOAL, "verification": {"mode": "legacy", "intent_semantic": True}},
            model=lambda base: Recording([[get(base, "/metrics", intent_id="m", objective_id="obj-1-1",
                                               covers=["metrics"], completion_conditions=text)]],
                                         {"verdict": "satisfied", "reason": "metrics text present", "missing": [],
                                          "items": {"metrics": {"verdict": "satisfied",
                                                                "reason": "the metrics path was read"}}}))
        self.assertNotIn("crash", result, result.get("crash"))
        by_role = result["usage"]["by_role"]
        # One call judges the free-text condition and the claimed coverage item together (same observations).
        self.assertEqual(by_role["verification"]["calls"], 1)
        self.assertEqual(result["verification_calls"]["intent_conditions+items"]["calls"], 1)
        self.assertEqual(result["objectives"][0]["gaps"], ["probe"])
        judged = next(j for j in result["completion_judgements"] if j["intent_ref"] == "m")
        self.assertEqual(judged["semantic"]["verdict"], "satisfied")
        self.assertTrue(judged["complete"])

    def test_satisfied_that_also_names_missing_evidence_is_not_a_pass(self):
        """The judge contract: `missing` names what is not established. `satisfied` together with a non-empty `missing`
        contradicts itself and must not complete the intent (not an error, not uncertainty: a refused condition)."""
        text = ["the page lists service metrics"]
        result = self.scenario(
            None, extra={"goal": GOAL, "verification": {"mode": "legacy", "intent_semantic": True}},
            model=lambda base: Recording([[get(base, "/metrics", intent_id="m", objective_id="obj-1-1",
                                               covers=["metrics"], completion_conditions=text)]],
                                         {"verdict": "satisfied", "reason": "looks fine", "missing": ["the metrics list"],
                                          "items": {"metrics": {"verdict": "satisfied", "reason": "read"}}}))
        judged = next(j for j in result["completion_judgements"] if j["intent_ref"] == "m")
        self.assertEqual((judged["verdict"], judged["complete"]), ("refused", False), judged)
        self.assertTrue(judged["semantic"]["reason"].startswith("judge_inconsistent"))
        self.assertEqual(judged["missing_evidence"], ["the metrics list"])

    def test_uncertain_semantic_verdict_is_not_a_pass_and_asks_for_a_replan(self):
        text = ["the page lists service metrics"]
        result = self.scenario(
            None, extra={"goal": GOAL, "verification": {"mode": "legacy", "intent_semantic": True}},
            model=lambda base: Recording([[get(base, "/metrics", intent_id="m", objective_id="obj-1-1",
                                               covers=["metrics"], completion_conditions=text)]],
                                         {"verdict": "uncertain", "reason": "cannot tell", "missing": ["metrics list"]}))
        judged = next(j for j in result["completion_judgements"] if j["intent_ref"] == "m")
        self.assertEqual((judged["verdict"], judged["complete"]), ("uncertain", False))
        self.assertEqual(judged["request_more"][0]["kind"], "replan")
        self.assertEqual(result["objectives"][0]["gaps"], ["metrics", "probe"])

    # ---- progress ------------------------------------------------------------------------------------------------
    def test_repeating_work_is_detected_replanned_once_then_ends_as_partial(self):
        def turns(base):
            return [[get(base, "/metrics", intent_id="first", objective_id="obj-1-1", covers=["metrics"])]] + [
                [get(base, f"/metrics?n={n}", intent_id=f"again-{n}")] for n in range(1, 13)]
        holder = {}

        def model(base):
            holder["p"] = Recording(turns(base))
            return holder["p"]
        result = self.scenario(None, runtime={"stall_rounds": 2, "max_steps": 200}, extra={"goal": GOAL}, model=model)
        events = [e["event"] for e in result["progress"]["events"]]
        self.assertEqual(events, ["replan_requested", "stalled"])
        self.assertEqual(result["status"], "stalled")
        self.assertEqual(result["termination_reason"], "partial_complete")
        self.assertTrue(any(p.get("stall") for p in holder["p"].prompts))          # the limited re-plan was told why
        self.assertLess(holder["p"].n, 12)                                           # and the run stopped spending calls
        self.assertEqual(result["objectives"][0]["gaps"], ["probe"])

    def test_the_step_ceiling_is_an_explicit_validated_safety_setting(self):
        result = self.scenario(None, runtime={"safety_step_ceiling": 0}, extra={"goal": GOAL},
                               model=lambda base: Recording([]))
        self.assertIn("safety_step_ceiling", result.get("crash", ""))
        result, _ = self._objective_run(("metrics", "probe"), runtime={"safety_step_ceiling": 500})
        self.assertEqual(result["termination_reason"], "goal_completed")   # a fixed step count never ends a run normally


    def test_a_model_reusing_an_existing_intent_id_does_not_end_the_assessment(self):
        """Seen with a real model: it copies ids from its context. Same read again is dropped; a new read gets a fresh id."""
        def turns(base):
            return [[get(base, "/metrics", intent_id="first")],
                    [get(base, "/metrics", intent_id="first", purpose="again"),          # known read, reused id
                     ("scoped_http_get", {"url": base + "/fixtures/probe", "purpose": "new read", "intent_id": "first"})]]
        result = self.scenario(None, extra={"goal": GOAL}, model=lambda base: Recording(turns(base)))
        self.assertNotIn("crash", result, result.get("crash"))
        self.assertNotEqual(result["status"], "failed", result.get("error"))
        reads = [i["text"] for i in result["intents"]]
        self.assertEqual(sum("/metrics" in t for t in reads), 1)                         # not repeated
        self.assertEqual(sum("/fixtures/probe" in t for t in reads), 1)                  # kept, under a fresh id
        ids = [i.get("intent_id") for i in result["intents"]]
        self.assertEqual(len(ids), len(set(ids)))


    def test_a_repeated_malformed_argument_drops_the_call(self):
        """Seen with a real model: an extra field on diagnostic_read_artifact, repeated after feedback."""
        bad = ("diagnostic_read_artifact", {"name": "diagnostic-1.json", "purpose": "extra field"})
        result = self.scenario(None, extra={"goal": GOAL}, model=lambda base: Recording(
            [[get(base, "/metrics", intent_id="m")], [bad], [bad], [get(base, "/fixtures/probe", intent_id="p")]]))
        self.assertNotIn("crash", result, result.get("crash"))
        self.assertNotEqual(result["status"], "failed", result.get("error"))

    def test_an_out_of_scope_proposal_is_dropped_never_run_and_reported_back(self):
        """One out-of-scope URL used to fail the whole Run. It is refused before anything runs, the in-scope proposal
        beside it still runs, and Strategy is told on its next turn why the other one was dropped."""
        holder = {}

        def model(base):
            holder["p"] = Recording([
                [get(base, "/metrics", intent_id="m"),
                 ("scoped_http_get", {"url": "http://elsewhere.invalid/x", "purpose": "out of scope", "intent_id": "x"}),
                 ("scoped_http_get", {"url": base + "/fixtures/probe", "purpose": "after x", "intent_id": "after-x",
                                      "depends_on": ["x"]})],
                [("scoped_http_get", {"url": "http://elsewhere.invalid/y", "purpose": "out of scope again"})],
            ])
            return holder["p"]
        result = self.scenario(None, extra={"goal": GOAL}, model=model)
        self.assertNotIn("crash", result, result.get("crash"))
        self.assertNotEqual(result["status"], "failed", result.get("error"))
        self.assertFalse([a for a in result["actions"] if "elsewhere.invalid" in str(a)])      # never executed
        reads = [i["text"] for i in result["intents"] if i["state"] != "blocked"]
        self.assertFalse([t for t in reads if "elsewhere.invalid" in t])                        # never queued as work
        refused = [i for i in result["intents"] if "elsewhere.invalid" in i["text"]]
        self.assertTrue(refused and all(i["state"] == "blocked"
                                        and i["status_reason"] == "policy_restricted:out_of_operator_scope" for i in refused))
        self.assertTrue([t for t in reads if "/metrics" in t])                                  # the in-scope one ran
        self.assertFalse([t for t in reads if "after x" in t])                                  # its dependent was dropped too
        told = [p["refused_last_turn"] for p in holder["p"].prompts if p.get("refused_last_turn")]
        self.assertTrue(told and "outside the declared scope" in told[0][0], told)


if __name__ == "__main__":
    unittest.main()
