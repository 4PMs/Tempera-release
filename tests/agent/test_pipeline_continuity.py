"""A Run must not die in the middle of the pipeline for reasons that have nothing to do with capability.

Each test reproduces a break seen when benchmark Runs ended unsolved: a goal the model could never mark met, one empty
reply ending the Run, one out-of-scope URL failing it, and a refused completion throwing away an observation that had
really been made. The model is scripted and the target is local; nothing here measures model quality.
"""
import json
import unittest
from types import SimpleNamespace

from tests.agent.test_planner_intent_contracts import PlannerContracts, get

# A benchmark-style goal: no Coverage items, so only a proof can meet it.
GOAL = {"description": "Read the exposed metrics page.", "goals": ["metrics page content confirmed"]}


def metrics_judge(prompt):
    """A stand-in for the independent goal judge: satisfied only when a cited observation shows a metrics exposition.
    It checks the wiring (what the judge is shown, what its verdict does), not how well a real model judges."""
    # The judge sees the goal's observations; the cited one must itself be part of what establishes the goal.
    shown = any("# TYPE" in (o.get("excerpt") or "") for o in prompt["observations"] if o.get("cited", True))
    return {"verdict": "satisfied" if shown else "unsatisfied",
            "reason": "metrics exposition observed" if shown else "the cited page does not show the goal",
            "missing": [] if shown else ["metrics content"]}


class Dynamic:
    """Each turn is a function (base, context) -> list of (tool, args), so ids can be read from what the planner is shown.
    `judge(prompt) -> dict` answers the goal judge (raise to simulate a failing verifier); coverage claims are credited."""
    model = "scripted-dynamic"

    def __init__(self, base, turns, judge=metrics_judge, coverage=None):
        self.base, self.turns, self.n, self.prompts = base, turns, 0, []
        self.judge, self.coverage, self.judge_prompts = judge, coverage, []

    def generate(self, system_prompt, user_prompt, max_tokens=None, tools=None, **kw):
        from tempera.agent.provider import PlannerToolCall
        usage = {"prompt_tokens": 10, "completion_tokens": 2}

        def answer(value):
            return SimpleNamespace(provider="scripted", model=self.model, content=json.dumps(value), tool_calls=(),
                                   finish_reason="stop", raw_response=None, usage=usage)
        if "customer's assessment goal" in system_prompt:
            prompt = json.loads(user_prompt)
            self.judge_prompts.append(prompt)
            return answer(self.judge(prompt))
        if "coverage items" in system_prompt:
            items = json.loads(user_prompt)["items"]
            credited = self.coverage if self.coverage is not None else items
            return answer({i: {"verdict": "satisfied" if i in credited else "unsatisfied", "reason": "judged"}
                           for i in items})
        calls = ()
        if any(t.get("function", {}).get("name") == "scoped_http_get" for t in (tools or ())):
            context = json.loads(user_prompt)
            self.prompts.append(context)
            if self.n < len(self.turns):
                calls = tuple(PlannerToolCall(name, args, f"c{self.n}-{i}")
                              for i, (name, args) in enumerate(self.turns[self.n](self.base, context)))
            self.n += 1
        return SimpleNamespace(provider="scripted", model=self.model, content="{}", tool_calls=calls,
                               finish_reason="stop", raw_response=None, usage=usage)


def fact_for(context, path):
    return next(f for f in context["facts"] if path in f["summary"])


def prove(context, path):
    return [("prove_goal", {"goal_id": context["open_goals"][0]["id"], "evidence_id": fact_for(context, path)["id"],
                            "reason": f"{path} was observed"})]


class PipelineContinuity(PlannerContracts):
    for _name in [n for n in dir(PlannerContracts) if n.startswith("test_")]:
        locals()[_name] = None
    del _name

    def run_with(self, turns, *, goal=GOAL, extra=None, runtime=None, **model_options):
        holder = {}

        def make(base):
            holder["m"] = Dynamic(base, turns, **model_options)
            return holder["m"]
        result = self.scenario(None, extra={"goal": goal, **(extra or {})}, runtime=runtime, model=make)
        self.assertNotIn("crash", result, result.get("crash"))
        return result, holder["m"]

    def test_a_goal_without_coverage_can_be_proved_from_an_observed_fact(self):
        result, _ = self.run_with([lambda b, c: [get(b, "/metrics")], lambda b, c: prove(c, "/metrics")])
        self.assertTrue(result["goal_met"])
        self.assertEqual(result["termination_reason"], "goal_completed")

    def test_a_proof_citing_an_unknown_goal_or_fact_is_dropped_and_reported_not_fatal(self):
        result, model = self.run_with([
            lambda b, c: [get(b, "/metrics")],
            lambda b, c: [("prove_goal", {"goal_id": 99999, "evidence_id": 99999, "reason": "guess"})],
            lambda b, c: prove(c, "/metrics"),
        ])
        self.assertNotEqual(result["status"], "failed", result.get("error"))
        told = [p["refused_last_turn"] for p in model.prompts if p.get("refused_last_turn")]
        self.assertTrue(told and "not an open goal" in told[0][0], told)
        self.assertTrue(result["goal_met"])

    def test_one_empty_plan_does_not_end_a_run_whose_goal_is_open(self):
        # turn 2 and its in-call retry are both empty; the Run is asked again instead of ending.
        result, model = self.run_with([
            lambda b, c: [get(b, "/fixtures/probe")], lambda b, c: [], lambda b, c: [],
            lambda b, c: [get(b, "/metrics")], lambda b, c: prove(c, "/metrics"),
        ])
        self.assertTrue(result["empty_plan_nudges"])
        self.assertTrue(any(p.get("stall", {}).get("empty_plan") for p in model.prompts))
        self.assertTrue(result["goal_met"], result["termination_reason"])

    def test_a_model_that_keeps_proposing_nothing_still_ends_the_run(self):
        result, _ = self.run_with([lambda b, c: [get(b, "/fixtures/probe")]])
        self.assertEqual(result["termination_reason"], "no_executable_intent")
        self.assertEqual(len(result["empty_plan_nudges"]), 2)

    def test_a_refused_completion_keeps_its_observation_for_findings_and_proofs(self):
        # The plan expects a 500 the target does not return: the completion is refused, but the read really happened.
        result, _ = self.run_with([
            lambda b, c: [get(b, "/metrics", intent_id="m", completion_conditions=["status_code:500"])],
            lambda b, c: [("report_finding", {
                "intent_id": next(i["id"] for i in c["intents"] if i.get("intent_id") == "m"),
                "fact_ids": [fact_for(c, "/metrics")["id"]], "name": "Metrics exposed", "severity": "low",
                "summary": "The metrics page is readable without authentication."})] + prove(c, "/metrics"),
        ])
        m = next(i for i in result["intents"] if i.get("intent_id") == "m")
        self.assertEqual((m["state"], m["status_reason"]), ("blocked", "completion_conditions_not_met"))
        self.assertTrue([f for f in result["facts"] if "/metrics" in f])     # the observation was kept
        self.assertEqual(len(result["findings"]), 1)                         # and could be cited
        self.assertFalse(result["finding_rejections"])
        self.assertTrue(result["goal_met"])


if __name__ == "__main__":
    unittest.main()
