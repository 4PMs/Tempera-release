import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from tempera.agent.planner import AssessmentPlanner, AssessmentPlannerError
from tempera.agent.run_usage import (
    RunClock,
    call_record,
    failed_call_record,
    pricing_from_config,
    summarize,
)

RATES = {"m1": {"input_per_million": 1.0, "output_per_million": 2.0}}


def response(model="m1", usage=None, provider="deepseek"):
    return SimpleNamespace(provider=provider, model=model, usage=usage, finish_reason="stop", tool_calls=())


def call(**values):
    base = {"agent": "planner", "attempt": 0, "ok": True, "model": "m1", "provider": "deepseek",
            "prompt_tokens": 1000, "completion_tokens": 500, "total_tokens": 1500,
            "cache_read_tokens": None, "cache_creation_tokens": None}
    return {**base, **values}


class CallRecords(unittest.TestCase):
    def test_reports_only_what_the_provider_gave(self):
        record = call_record(response(usage={"prompt_tokens": 10, "completion_tokens": 4}),
                             agent="planner", index=0, attempt=0, duration_sec=1.23456,
                             requested_model="deepseek-chat")
        self.assertEqual((record["prompt_tokens"], record["completion_tokens"], record["total_tokens"]), (10, 4, 14))
        self.assertIsNone(record["cache_read_tokens"])
        self.assertEqual(record["duration_sec"], 1.235)
        self.assertEqual((record["requested_model"], record["model"]), ("deepseek-chat", "m1"))

    def test_missing_or_invalid_counts_stay_none(self):
        record = call_record(response(usage={"prompt_tokens": "9", "completion_tokens": True}),
                             agent="planner", index=0, attempt=0, duration_sec=0)
        self.assertEqual([record[k] for k in ("prompt_tokens", "completion_tokens", "total_tokens")], [None] * 3)

    def test_records_carry_no_prompt_text_or_secrets(self):
        record = call_record(response(usage={"prompt_tokens": 1, "api_key": "sk-secret", "messages": "hi"}),
                             agent="planner", index=0, attempt=0, duration_sec=0)
        self.assertNotIn("sk-secret", json.dumps(record))
        failed = failed_call_record(SimpleNamespace(model="m1"), agent="planner", index=1, attempt=1,
                                    duration_sec=0.5, error=RuntimeError("Bearer sk-secret failed"))
        self.assertEqual(failed["error"], "RuntimeError")
        self.assertNotIn("sk-secret", json.dumps(failed))
        self.assertFalse(failed["ok"])


class Summary(unittest.TestCase):
    def test_totals_per_agent_retries_and_failures(self):
        calls = [call(), call(attempt=1, prompt_tokens=200, completion_tokens=100, total_tokens=300),
                 call(ok=False, attempt=1, prompt_tokens=None, completion_tokens=None, total_tokens=None),
                 call(agent="worker", prompt_tokens=50, completion_tokens=50, total_tokens=100)]
        result = summarize(calls)
        self.assertEqual((result["calls"], result["failed_calls"], result["retries"]), (4, 1, 2))
        self.assertEqual(result["total_tokens"], 1900)
        self.assertEqual(result["by_agent"]["planner"]["total_tokens"], 1800)
        self.assertEqual(result["by_agent"]["worker"]["calls"], 1)
        self.assertEqual((result["model"], result["provider"], result["scope"]), ("m1", "deepseek", "run"))

    def test_no_token_data_gives_none_not_zero(self):
        result = summarize([call(prompt_tokens=None, completion_tokens=None, total_tokens=None)])
        self.assertIsNone(result["total_tokens"])
        self.assertIsNone(result["cost_usd"])

    def test_several_models_leave_model_unset(self):
        result = summarize([call(), call(model="m2")])
        self.assertIsNone(result["model"])
        self.assertEqual(result["models"], ["m1", "m2"])

    def test_resumed_run_is_whole_run_scope_only_when_earlier_sessions_were_read(self):
        # Earlier sessions are now carried over from the previous report, so a resume alone no longer shortens the scope.
        self.assertEqual(summarize([call()], resumed=True)["scope"], "run")
        self.assertEqual(summarize([call()], resumed=True, prior_unavailable=True)["scope"], "session")

    def test_no_calls_at_all(self):
        result = summarize([])
        self.assertEqual((result["calls"], result["cost_usd"], result["cost_complete"]), (0, None, False))


class Cost(unittest.TestCase):
    def test_no_rates_means_no_cost(self):
        self.assertIsNone(summarize([call()])["cost_usd"])

    def test_cost_from_operator_rates(self):
        result = summarize([call()], pricing=RATES)
        self.assertEqual(result["cost_usd"], 0.002)  # (1000*1 + 500*2) / 1e6
        self.assertEqual((result["cost_basis"], result["cost_complete"]), ("operator_rates", True))

    def test_cached_prompt_tokens_use_the_cache_rate_when_given(self):
        rates = {"m1": {**RATES["m1"], "cache_read_per_million": 0.1}}
        result = summarize([call(cache_read_tokens=600)], pricing=rates)
        self.assertEqual(result["cost_usd"], 0.00146)  # (400*1 + 600*0.1 + 500*2) / 1e6

    def test_unpriced_or_failed_calls_make_the_cost_incomplete(self):
        result = summarize([call(), call(model="other"), call(ok=False, prompt_tokens=None)], pricing=RATES)
        self.assertEqual(result["cost_usd"], 0.002)
        self.assertFalse(result["cost_complete"])

    def test_malformed_pricing_is_ignored(self):
        bad = {"pricing": {"m": {"input_per_million": "1"}, "n": 3,
                           "o": {"input_per_million": -1, "output_per_million": 1}}}
        self.assertEqual(pricing_from_config(bad), {})
        self.assertEqual(pricing_from_config({}), {})
        self.assertIn("m1", pricing_from_config({"pricing": RATES}))


class Clock(unittest.TestCase):
    def test_clock_reports_times_and_non_negative_duration(self):
        timing = RunClock().stop()
        self.assertGreaterEqual(timing["duration_sec"], 0)
        self.assertLessEqual(timing["started_at"], timing["ended_at"])


class PlannerRecordsCalls(unittest.TestCase):
    def planner(self, model, directory):
        planner = AssessmentPlanner("http://127.0.0.1/", None, None, model, Path(directory))
        planner._context = lambda state: {}
        return planner

    def test_every_attempt_is_recorded_and_persisted(self):
        replies = iter([response(usage={"prompt_tokens": 10, "completion_tokens": 2}),
                        response(usage={"prompt_tokens": 20, "completion_tokens": 3})])
        model = SimpleNamespace(generate=lambda system_prompt, user_prompt, max_tokens=None: next(replies))
        with tempfile.TemporaryDirectory() as directory:
            planner = self.planner(model, directory)
            planner({"intents": {"i": 1}, "constraints": ()})
            self.assertEqual([c["attempt"] for c in planner.usage_calls], [0, 1])
            self.assertTrue(all(c["agent"] == "planner" and c["ok"] for c in planner.usage_calls))
            saved = json.loads((Path(directory) / "usage.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["total_tokens"], 35)

    def test_a_failing_provider_call_is_recorded_without_its_message(self):
        def generate(system_prompt, user_prompt, max_tokens=None):
            raise RuntimeError("Bearer sk-secret")
        with tempfile.TemporaryDirectory() as directory:
            planner = self.planner(SimpleNamespace(model="m1", generate=generate), directory)
            with self.assertRaises(AssessmentPlannerError):
                planner({"intents": {"i": 1}, "constraints": ()})
            (failed,) = planner.usage_calls
            self.assertEqual((failed["ok"], failed["error"], failed["model"]), (False, "RuntimeError", "m1"))
            self.assertNotIn("sk-secret", (Path(directory) / "usage.json").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
