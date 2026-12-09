import inspect
import io
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import URLError

from tempera.agent import aitl
from tempera.agent.run_usage import (
    MeteredProvider,
    UsageLog,
    combine_sessions,
    normalize_usage,
    prior_calls,
    summarize,
)
from tempera.roe_rs.core import model_client
from tempera.roe_rs.core.model_client import ModelClient


def reply(usage, model="m1", provider="p"):
    return SimpleNamespace(provider=provider, model=model, usage=usage, finish_reason="stop", tool_calls=(), content="{}")


class Normalisation(unittest.TestCase):
    def test_chat_completions_with_deepseek_cache_fields(self):
        usage = normalize_usage({"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120,
                                 "prompt_cache_hit_tokens": 60, "prompt_cache_miss_tokens": 40})
        self.assertEqual((usage["prompt_tokens"], usage["completion_tokens"], usage["cache_read_tokens"]), (100, 20, 60))

    def test_openai_responses_names_are_read(self):
        usage = normalize_usage({"input_tokens": 50, "output_tokens": 5, "total_tokens": 55,
                                 "input_tokens_details": {"cached_tokens": 30}})
        self.assertEqual((usage["prompt_tokens"], usage["completion_tokens"], usage["total_tokens"],
                          usage["cache_read_tokens"]), (50, 5, 55, 30))

    def test_openai_chat_cached_tokens(self):
        usage = normalize_usage({"prompt_tokens": 10, "completion_tokens": 1,
                                 "prompt_tokens_details": {"cached_tokens": 4}})
        self.assertEqual(usage["cache_read_tokens"], 4)

    def test_unknown_missing_or_invalid_stay_none_not_zero(self):
        for raw in (None, {}, {"tokens": 5}, {"prompt_tokens": -1, "completion_tokens": "7", "input_tokens": True}):
            with self.subTest(raw):
                usage = normalize_usage(raw)
                self.assertTrue(all(value is None for value in usage.values()), usage)


def record(**values):
    base = {"agent": "planner", "ok": True, "model": "m1", "provider": "p", "attempt": 0,
            "prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12,
            "cache_read_tokens": None, "cache_creation_tokens": None}
    return {**base, **values}


class Completeness(unittest.TestCase):
    def test_fully_measured_run_is_complete(self):
        result = summarize([record(), record(agent="worker_constraints")])
        self.assertEqual((result["completeness"], result["partial_reasons"]), ("complete", []))

    def test_each_reason_for_a_short_total_is_named(self):
        result = summarize([record(total_tokens=None, prompt_tokens=None, completion_tokens=None),
                            record(ok=False, prompt_tokens=None, completion_tokens=None, total_tokens=None)],
                           resumed=True, prior_unavailable=True)
        self.assertEqual(result["completeness"], "partial")
        self.assertEqual(result["partial_reasons"], ["calls_without_token_counts", "failed_calls_cost_unknown",
                                                     "earlier_sessions_unavailable"])
        self.assertEqual((result["unmeasured_calls"], result["scope"]), (1, "session"))
        self.assertEqual(result["total_tokens"], None)  # nothing measured: unknown, not 0


class MeteredProviders(unittest.TestCase):
    def provider(self):
        def generate(system_prompt, user_prompt, max_tokens=None, thinking=None, timeout_seconds=None):
            if user_prompt == "boom":
                raise RuntimeError("Bearer sk-secret")
            return reply({"prompt_tokens": 7, "completion_tokens": 3})
        return SimpleNamespace(model="m1", generate=generate)

    def test_keeps_the_signature_callers_inspect(self):
        metered = MeteredProvider(self.provider(), UsageLog(), "response_reviewer")
        self.assertEqual(list(inspect.signature(metered.generate).parameters),
                         ["system_prompt", "user_prompt", "max_tokens", "thinking", "timeout_seconds"])
        self.assertEqual(metered.model, "m1")

    def test_records_success_and_failure_under_the_agent_name(self):
        log = UsageLog()
        metered = MeteredProvider(self.provider(), log, "worker_constraints")
        metered.generate(system_prompt="s", user_prompt="ok")
        with self.assertRaises(RuntimeError):
            metered.generate(system_prompt="s", user_prompt="boom")
        self.assertEqual([(c["agent"], c["ok"], c["total_tokens"]) for c in log.calls],
                         [("worker_constraints", True, 10), ("worker_constraints", False, None)])
        self.assertNotIn("sk-secret", json.dumps(log.calls))

    def test_concurrent_calls_all_land_with_unique_indexes(self):
        log = UsageLog()
        metered = MeteredProvider(self.provider(), log, "worker_constraints")
        threads = [threading.Thread(target=lambda: [metered.generate(system_prompt="s", user_prompt="ok")
                                                    for _ in range(25)]) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(log.calls), 200)
        self.assertEqual(sorted(c["index"] for c in log.calls), list(range(200)))


class Response:
    def __init__(self, payload):
        self.body = io.BytesIO(json.dumps(payload).encode("utf-8"))

    def __enter__(self):
        return self.body

    def __exit__(self, *exc):
        return False


class OtherCallPaths(unittest.TestCase):
    def test_approval_judge_failures_are_recorded_per_attempt(self):
        judge = aitl.AitlJudge(base_url="http://judge.invalid/v1", model="judge-1", api_key_env="TEST_JUDGE_KEY")
        judge.usage_log = UsageLog()
        action = SimpleNamespace(method="GET", url="http://t/", body=None, headers={})
        with patch.dict(os.environ, {"TEST_JUDGE_KEY": "sk-secret"}), \
                patch.object(aitl, "urlopen", side_effect=URLError("down")), \
                patch.object(aitl, "action_input", return_value={}):
            verdict = judge.judge(action)
        self.assertEqual(verdict.action, "ask")
        calls = judge.usage_log.calls
        self.assertEqual([(c["agent"], c["ok"], c["attempt"], c["error"]) for c in calls],
                         [("approval_judge", False, 0, "URLError"), ("approval_judge", False, 1, "URLError")])
        self.assertNotIn("sk-secret", json.dumps(calls))

    def test_approval_judge_success_keeps_the_providers_token_counts(self):
        judge = aitl.AitlJudge(base_url="http://judge.invalid/v1", model="judge-1", api_key_env="TEST_JUDGE_KEY")
        judge.usage_log = UsageLog()
        envelope = {"choices": [{"message": {"content": "not json"}}],
                    "usage": {"prompt_tokens": 40, "completion_tokens": 5}}
        with patch.dict(os.environ, {"TEST_JUDGE_KEY": "k"}), \
                patch.object(aitl, "urlopen", return_value=Response(envelope)), \
                patch.object(aitl, "action_input", return_value={}):
            judge.judge(SimpleNamespace())
        first = judge.usage_log.calls[0]
        self.assertEqual((first["agent"], first["model"], first["prompt_tokens"], first["completion_tokens"]),
                         ("approval_judge", "judge-1", 40, 5))

    def test_response_screener_records_ollama_token_counts(self):
        client = ModelClient(model="qwen3:4b")
        client.usage_log = UsageLog()
        envelope = {"response": "{}", "done": True, "prompt_eval_count": 120, "eval_count": 30}
        with patch.object(model_client, "urlopen", return_value=Response(envelope)):
            client._generate_batch({"prompt": "x"}, 0, 1)
        (call,) = client.usage_log.calls
        self.assertEqual((call["agent"], call["provider"], call["model"], call["total_tokens"]),
                         ("response_screener", "ollama", "qwen3:4b", 150))

    def test_screener_records_the_model_the_provider_says_answered(self):
        client = ModelClient(model="deepseek-chat", api="openai", api_key_env="TEST_SCREENER_KEY")
        client.usage_log = UsageLog()
        envelope = {"model": "deepseek-flash", "choices": [{"message": {"content": "{}"}}],
                    "usage": {"prompt_tokens": 9, "completion_tokens": 1, "prompt_cache_hit_tokens": 4}}
        with patch.dict(os.environ, {"TEST_SCREENER_KEY": "k"}), \
                patch.object(model_client, "urlopen", return_value=Response(envelope)):
            client._generate_openai({"system": "s", "prompt": "p", "format": {}}, 0, 1)
        (call,) = client.usage_log.calls
        self.assertEqual((call["model"], call["total_tokens"], call["cache_read_tokens"]), ("deepseek-flash", 10, 4))

    def test_response_screener_failure_is_recorded_not_dropped(self):
        client = ModelClient(model="qwen3:4b")
        client.usage_log = UsageLog()
        with patch.object(model_client, "urlopen", side_effect=URLError("down")):
            with self.assertRaises(model_client.ModelClientError):
                client._generate_batch({"prompt": "x"}, 0, 1)
        (call,) = client.usage_log.calls
        self.assertEqual((call["agent"], call["ok"], call["error"]), ("response_screener", False, "URLError"))

    def test_without_a_log_nothing_changes(self):
        client = ModelClient(model="qwen3:4b")
        with patch.object(model_client, "urlopen", return_value=Response({"response": "{}", "done": True})):
            client._generate_batch({"prompt": "x"}, 0, 1)  # must not raise


class ResumeAggregation(unittest.TestCase):
    def test_earlier_sessions_are_kept_and_numbered_once(self):
        earlier = [record(agent="planner", session=1, index=0), record(agent="planner", session=1, index=1)]
        calls = combine_sessions(earlier, [record(agent="planner")], [record(agent="response_screener")])
        self.assertEqual([c["index"] for c in calls], [0, 1, 2, 3])
        self.assertEqual([c["session"] for c in calls], [1, 1, 2, 2])
        result = summarize(calls)
        self.assertEqual((result["calls"], result["total_tokens"], result["sessions"]), (4, 48, 2))
        self.assertEqual(sorted(result["by_agent"]), ["planner", "response_screener"])

    def test_third_session_follows_the_latest(self):
        calls = combine_sessions([record(session=1), record(session=2)], [record()])
        self.assertEqual(calls[-1]["session"], 3)

    def test_prior_calls_cases(self):
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)
            self.assertEqual(prior_calls(run), ([], True))  # no report: unknown
            (run / "report.json").write_text("{not json")
            self.assertEqual(prior_calls(run), ([], True))
            (run / "report.json").write_text(json.dumps({"status": "waiting"}))
            self.assertEqual(prior_calls(run), ([], False))  # readable, no model calls were made
            (run / "report.json").write_text(json.dumps({"usage": {"calls": "nope"}}))
            self.assertEqual(prior_calls(run), ([], True))
            (run / "report.json").write_text(json.dumps({"usage": {"calls": [record()]}}))
            self.assertEqual(len(prior_calls(run)[0]), 1)
            self.assertFalse(prior_calls(run)[1])


if __name__ == "__main__":
    unittest.main()
