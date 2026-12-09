"""Regression for AssessmentPlanner's provider-error classification (Phase 5 / ARTEX IsQuotaExhaustedMessage
parity): a 429 carrying explicit account/billing exhaustion text must be told apart from an ordinary, retryable
rate limit, and auth/upstream/timeout failures must each get their own code instead of one generic bucket."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import requests

from tempera.agent.provider import PlannerProviderError
from tempera.agents.strategy.planner import AssessmentPlanner, AssessmentPlannerError


class ProviderErrorClassification(unittest.TestCase):
    def _run(self, generate):
        with tempfile.TemporaryDirectory() as directory:
            planner = AssessmentPlanner(
                "http://127.0.0.1/", None, None,
                SimpleNamespace(model="m1", generate=generate), Path(directory),
            )
            planner._context = lambda state: {}
            with self.assertRaises(AssessmentPlannerError) as ctx:
                planner({"intents": {"i": 1}, "constraints": ()})
            return ctx.exception

    def test_quota_exhausted_body_is_not_a_plain_rate_limit(self):
        def generate(system_prompt, user_prompt, max_tokens=None):
            raise PlannerProviderError(
                "failed", http_status=429,
                body='{"error":{"message":"You exceeded your current quota, please check billing"}}',
            )
        exc = self._run(generate)
        self.assertEqual(exc.code, "planner_provider_quota_exhausted")

    def test_ordinary_429_without_quota_text_is_rate_limited(self):
        def generate(system_prompt, user_prompt, max_tokens=None):
            raise PlannerProviderError(
                "failed", http_status=429,
                body='{"error":"rate limit exceeded, too many requests, retry later"}',
            )
        exc = self._run(generate)
        self.assertEqual(exc.code, "planner_provider_rate_limited")

    def test_401_is_auth_failed(self):
        def generate(system_prompt, user_prompt, max_tokens=None):
            raise PlannerProviderError("failed", http_status=401, body="invalid api key")
        exc = self._run(generate)
        self.assertEqual(exc.code, "planner_provider_auth_failed")

    def test_5xx_is_upstream_error(self):
        def generate(system_prompt, user_prompt, max_tokens=None):
            raise PlannerProviderError("failed", http_status=503, body="service unavailable")
        exc = self._run(generate)
        self.assertEqual(exc.code, "planner_provider_upstream_error")

    def test_timeout_is_classified_distinctly(self):
        def generate(system_prompt, user_prompt, max_tokens=None):
            raise requests.exceptions.Timeout("read timed out")
        exc = self._run(generate)
        self.assertEqual(exc.code, "planner_provider_timeout")

    def test_raw_http_error_reads_status_and_body_from_the_response(self):
        def generate(system_prompt, user_prompt, max_tokens=None):
            response = SimpleNamespace(status_code=429, text="quota_exceeded: insufficient_quota")
            raise requests.exceptions.HTTPError(response=response)
        exc = self._run(generate)
        self.assertEqual(exc.code, "planner_provider_quota_exhausted")

    def test_unclassified_failure_keeps_the_generic_fallback_code(self):
        def generate(system_prompt, user_prompt, max_tokens=None):
            raise RuntimeError("boom")
        exc = self._run(generate)
        self.assertEqual(exc.code, "planner_provider_call_failed")

    def test_classification_never_exposes_the_providers_response_body(self):
        # The body is read only to tell quota exhaustion apart from an ordinary rate limit; it must never reach
        # the raised error's own message, since that message is what a log, report or CLI surface ultimately shows.
        secret = "sk-live-do-not-leak-1234567890"
        for status, body in (
            (429, f'{{"error":{{"message":"You exceeded your current quota","api_key":"{secret}"}}}}'),
            (401, f"invalid api key: {secret}"),
            (503, f"upstream failure, trace={secret}"),
        ):
            def generate(system_prompt, user_prompt, max_tokens=None, _status=status, _body=body):
                raise PlannerProviderError("failed", http_status=_status, body=_body)
            exc = self._run(generate)
            self.assertNotIn(secret, str(exc))
            self.assertNotIn(secret, exc.code)

    def test_a_body_over_300_characters_is_truncated_before_classification_even_sees_it(self):
        oversized = "x" * 10_000 + "insufficient_quota"  # the matching phrase falls outside the stored 300 chars
        exc = PlannerProviderError("failed", http_status=429, body=oversized)
        self.assertLessEqual(len(exc.body), 300)
        self.assertNotIn("insufficient_quota", exc.body)


if __name__ == "__main__":
    unittest.main()
