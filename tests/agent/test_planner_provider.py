import unittest
from unittest.mock import patch

import requests

from tempera.agent.fallback import FallbackPlannerProvider
from tempera.agent.provider import (
    DeepSeekProvider,
    PlannerModelResponse,
    PlannerProviderError,
)


class PlannerProvider(unittest.TestCase):
    def test_deepseek_retries_incomplete_chunked_response(self):
        provider = DeepSeekProvider(api_key="test", model="test")
        response = type("Response", (), {
            "status_code": 200,
            "json": lambda self: {"choices": [{"message": {"content": "{}"}}], "model": "test"},
            "text": "{}",
        })()

        with patch("tempera.agent.provider.requests.post",
                   side_effect=[requests.exceptions.ChunkedEncodingError(), response]) as post:
            result = provider.generate(system_prompt="system", user_prompt="user")

        self.assertEqual(result.content, "{}")
        self.assertEqual(post.call_count, 2)

    def test_deepseek_http_error_is_a_typed_provider_error(self):
        provider = DeepSeekProvider(api_key="test", model="test")
        response = type("Response", (), {
            "status_code": 429,
            "text": '{"error":"rate limit exceeded"}',
        })()

        with patch("tempera.agent.provider.requests.post", return_value=response), \
                self.assertRaises(PlannerProviderError) as ctx:
            provider.generate(system_prompt="system", user_prompt="user")

        self.assertEqual(ctx.exception.http_status, 429)
        self.assertIn("rate limit", ctx.exception.body)

    def test_deepseek_transport_failures_are_wrapped_not_leaked_raw(self):
        # A raw requests exception escaping a provider makes every caller special-case
        # transport failures. DeepSeek must report PlannerProviderError like the other
        # providers, keeping the original exception as __cause__ for classification.
        provider = DeepSeekProvider(api_key="sk-secret-123", model="test")
        for error in (
            requests.exceptions.Timeout("read timed out"),
            requests.exceptions.ConnectionError("connection refused"),
            requests.exceptions.RequestException("boom"),
        ):
            with patch("tempera.agent.provider.requests.post", side_effect=error) as post, \
                    self.assertRaises(PlannerProviderError) as ctx:
                provider.generate(system_prompt="system", user_prompt="user")

            self.assertEqual(post.call_count, 1)
            self.assertIsInstance(ctx.exception.__cause__, type(error))
            self.assertNotIn("sk-secret-123", str(ctx.exception))

    def test_deepseek_timeout_is_still_classified_as_a_timeout(self):
        provider = DeepSeekProvider(api_key="test", model="test")

        with patch("tempera.agent.provider.requests.post",
                   side_effect=requests.exceptions.Timeout("read timed out")), \
                self.assertRaises(PlannerProviderError) as ctx:
            provider.generate(system_prompt="system", user_prompt="user")

        from tempera.agents.strategy.planner import _classify_provider_error

        code, status = _classify_provider_error(ctx.exception)
        self.assertEqual((code, status), ("planner_provider_timeout", None))

    def test_fallback_retries_a_wrapped_transport_interruption(self):
        class Primary:
            model = "primary"

            def generate(self, **_kwargs):
                try:
                    raise requests.exceptions.ChunkedEncodingError("cut")
                except requests.exceptions.ChunkedEncodingError as exc:
                    raise PlannerProviderError("DeepSeek 응답 스트림이 중단되었습니다.") from exc

        class Secondary:
            model = "secondary"

            def generate(self, **_kwargs):
                return PlannerModelResponse(
                    content="{}", provider="secondary", model="secondary"
                )

        result = FallbackPlannerProvider([Primary(), Secondary()]).generate()

        self.assertEqual(result.provider, "secondary")


if __name__ == "__main__":
    unittest.main()
