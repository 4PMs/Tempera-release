import json
import unittest
from types import SimpleNamespace

from tests.benchmark.run_verification import evaluate


class Judge:
    """Stands in for the model. ``answer`` maps nothing: it is called with the prompt and returns what the test scripted."""
    model = "scripted"

    def __init__(self, reply):
        self.reply, self.prompts = reply, []

    def generate(self, *, system_prompt, user_prompt, **kw):
        self.prompts.append(user_prompt)
        body = json.loads(user_prompt)["response"]
        content = self.reply(body)
        return SimpleNamespace(content=json.dumps(content), usage={"prompt_tokens": 100, "completion_tokens": 10})


def lying(body):                 # claims support, quotes something that is not in the body
    return {"decision": "supports", "quote": "text that was never in the response"}


def honest_yes(body):            # supports, sufficient, with a real quote
    return {"decision": "supports", "sufficiency": "sufficient", "rationale": "shows it", "quote": body.strip().splitlines()[0]}


def partial_yes(body):           # a real quote, but the response is only part of the evidence
    return {"decision": "supports", "sufficiency": "partial", "rationale": "resembles it", "quote": body.strip().splitlines()[0]}


def says_no(body):
    return {"decision": "does_not_support", "quote": ""}


class Guards(unittest.TestCase):
    def test_without_a_model_nothing_changes(self):
        self.assertEqual(evaluate()["verified"], 6)

    def test_a_quote_that_is_not_in_the_body_is_not_accepted(self):
        r = evaluate(provider=Judge(lying))
        self.assertEqual(r["verified"], 6)
        self.assertEqual(r["false_verified"], 0)

    def test_a_model_that_says_yes_cannot_rescue_agent_only_evidence_or_override_a_rule(self):
        judge = Judge(honest_yes)
        r = evaluate(provider=judge)
        per = r["per_case"]
        for case in ("metrics-agent-only", "env-agent-only"):          # gate failed: never asked, never verified
            self.assertEqual(per[case], "inconclusive")
        for case in ("health-as-metrics", "metrics-claimed-as-env", "404-claimed-metrics"):   # rule refuted: stays refuted
            self.assertEqual(per[case], "refuted")
        self.assertEqual(per["env-redacted-away"], "inconclusive")      # a rule looked and could not settle it
        self.assertGreater(len(judge.prompts), 0)

    def test_a_real_quote_is_not_enough_without_sufficiency_and_the_reason_is_recorded(self):
        base, partial = evaluate(), evaluate(provider=Judge(partial_yes))
        self.assertEqual(partial["verified"], base["verified"])
        self.assertEqual(partial["false_verified"], 0)

    def test_the_model_can_only_add_verified_never_refute(self):
        base, hybrid = evaluate(), evaluate(provider=Judge(says_no))
        self.assertEqual((hybrid["refuted"], hybrid["verified"]), (base["refuted"], base["verified"]))

    def test_cost_is_recorded_per_call(self):
        r = evaluate(provider=Judge(honest_yes))
        cost = r["verification_cost"]
        self.assertEqual(cost["model_tokens"], cost["model_calls"] * 110)
        self.assertGreater(cost["model_calls"], 0)
        self.assertLess(cost["model_calls"], r["observations"])         # only the rule-unsupported ones were asked


if __name__ == "__main__":
    unittest.main()
