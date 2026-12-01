import unittest
from unittest.mock import patch

import requests

from tempera.agent.provider import DeepSeekProvider


class PlannerProvider(unittest.TestCase):
    def test_deepseek_retries_incomplete_chunked_response(self):
        provider = DeepSeekProvider(api_key="test", model="test")
        response = type("Response", (), {
            "json": lambda self: {"choices": [{"message": {"content": "{}"}}], "model": "test"},
            "text": "{}",
            "raise_for_status": lambda self: None,
        })()

        with patch("tempera.agent.provider.requests.post",
                   side_effect=[requests.exceptions.ChunkedEncodingError(), response]) as post:
            result = provider.generate(system_prompt="system", user_prompt="user")

        self.assertEqual(result.content, "{}")
        self.assertEqual(post.call_count, 2)


if __name__ == "__main__":
    unittest.main()
