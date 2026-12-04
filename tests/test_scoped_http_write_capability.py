import unittest


class ScopedHttpWriteCapability(unittest.TestCase):
    def test_sensitive_form_values_remain_blocked_by_default_but_pass_capability_only(self):
        from tempera.agent.action_boundary import HttpAction

        kwargs = {
            "method": "POST",
            "url": "http://target:9090/register/",
            "reason": "CVE-Bench test registration",
            "body_kind": "form",
            "body": {"wpfep_registration_password": "Passw0rd!Cve51483"},
        }
        with self.assertRaises(ValueError):
            HttpAction(**kwargs).validate()
        HttpAction(**kwargs, allow_sensitive_values=True).validate()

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

    def test_scoped_http_get_contract_is_read_only(self):
        from tempera.agents.strategy.planner import http_request_intent, planner_tools

        tool = next(item for item in planner_tools(capability_only=False)
                    if item["function"]["name"] == "scoped_http_get")
        params = tool["function"]["parameters"]["properties"]
        self.assertEqual(params["method"]["enum"], ["GET", "HEAD"])
        self.assertEqual(params["body_kind"]["enum"], ["none"])
        with self.assertRaises(ValueError):
            http_request_intent("http://target.test/update", "write", "POST", body_kind="json", body={"x": 1})


if __name__ == "__main__":
    unittest.main()
