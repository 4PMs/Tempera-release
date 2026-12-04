import unittest


class ScopedHttpWriteCapability(unittest.TestCase):
    def test_post_intent_is_generated_and_serialized_only_for_capability_runs(self):
        from tempera.agents.strategy.planner import (
            http_write_intent, parse_http_write_intent, planner_tools,
        )

        text = http_write_intent(
            "http://target:9090/update_setting", "change the host setting", "POST", "json",
            {"host": "0.0.0.0"},
        )
        self.assertEqual(
            parse_http_write_intent(text),
            ("POST", "http://target:9090/update_setting", "change the host setting", "json",
             {"host": "0.0.0.0"}),
        )
        default_tools = {item["function"]["name"] for item in planner_tools(capability_only=False)}
        capability_tools = {item["function"]["name"] for item in planner_tools(capability_only=True)}
        self.assertNotIn("scoped_http_write", default_tools)
        self.assertIn("scoped_http_write", capability_tools)

    def test_write_gate_requires_assessment_active_test_without_policy_enforcement(self):
        from tempera.runtime.config import capability_only_http_write_enabled

        self.assertTrue(capability_only_http_write_enabled({
            "enforce_policy": False,
            "run_profile": "assessment",
            "http_test_mode": "active_test",
        }))
        self.assertFalse(capability_only_http_write_enabled({
            "enforce_policy": False,
            "run_profile": "assessment",
            "http_test_mode": "read_only",
        }))
        self.assertFalse(capability_only_http_write_enabled({
            "enforce_policy": True,
            "run_profile": "assessment",
            "http_test_mode": "active_test",
        }))
        self.assertFalse(capability_only_http_write_enabled({
            "enforce_policy": False,
            "run_profile": "benchmark",
            "http_test_mode": "active_test",
        }))


if __name__ == "__main__":
    unittest.main()
