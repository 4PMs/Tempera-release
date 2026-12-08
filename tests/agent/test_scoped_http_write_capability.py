import json
import unittest
import tempfile
from pathlib import Path
from types import SimpleNamespace


class ScopedHttpWriteCapability(unittest.TestCase):
    def test_html_observation_extracts_unique_script_sources(self):
        from tempera.tools.worker_dispatch import _observed_scripts

        body = (
            b'<script src="/wp-content/plugins/ht-mega-pro-for-elementor/assets/js/xyz.js?ver=1.2.3"></script>'
            b'<script src="/same.js"></script><script src="/same.js"></script>'
        )
        self.assertEqual(
            _observed_scripts(body),
            (
                "/wp-content/plugins/ht-mega-pro-for-elementor/assets/js/xyz.js?ver=1.2.3",
                "/same.js",
            ),
        )

    def test_structural_action_uses_hidden_input_value_not_form_submit_url(self):
        from tempera.tools.worker_dispatch import _observed_structural_values

        body = (
            b'<form action="http://target.test/register/" method="post">'
            b'<input type="hidden" name="action" value="registration">'
            b'</form>'
        )
        self.assertEqual(
            _observed_structural_values(body)["action"],
            "registration",
        )

    def test_html_field_observation_ignores_style_attributes_and_reads_inline_script(self):
        from tempera.tools.worker_dispatch import _observed_text_field_keys

        body = (
            b'<style>body { border-color: red; }</style>'
            b'<script>formData.append("reg_name", username);</script>'
        )
        self.assertEqual(_observed_text_field_keys(body), frozenset({"reg_name"}))

    def test_html_structural_observation_ignores_form_and_style_text(self):
        from tempera.tools.worker_dispatch import _observed_structural_values

        body = (
            b'<style>action: "not-a-request";</style>'
            b'<form action="/submit"><input type="hidden" name="nonce" value="fresh"></form>'
            b'<script>const data = {action: "registration"};</script>'
        )
        self.assertEqual(
            _observed_structural_values(body),
            {"nonce": "fresh", "action": "registration"},
        )

    @staticmethod
    def _dispatcher(*, evidence_body=b"", prior=()):
        from tempera.agent.action_boundary import ActionOutcome
        from tempera.tools.worker_dispatch import WorkerToolDispatcher

        evidence = SimpleNamespace(
            read=lambda _digest: evidence_body,
            put_response=lambda _outcome: "response-digest",
        )
        boundary = SimpleNamespace(
            scope=SimpleNamespace(impact_policy=None),
            execute=lambda *args, **kwargs: ActionOutcome(
                "filtered", "allow", status_code=200, body=b"ok", action_id="action-1"
            ),
        )
        store = SimpleNamespace(worker_still_active=lambda *args, **kwargs: True)
        return WorkerToolDispatcher(
            store, boundary, evidence, task_id=1, capability_only=True,
            prior_observations=lambda: list(prior),
        )

    @staticmethod
    def _intent():
        return {"id": 1, "owner": "worker-1", "pause_generation": 0}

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
        self.assertTrue(capability_only_http_write_enabled({
            "enforce_policy": False,
            "run_profile": "benchmark",
            "http_test_mode": "active_test",
        }))

    def test_scoped_http_get_contract_is_read_only(self):
        from tempera.agents.strategy.planner import http_request_intent, parse_http_request_intent, planner_tools

        tool = next(item for item in planner_tools(capability_only=False)
                    if item["function"]["name"] == "scoped_http_get")
        params = tool["function"]["parameters"]["properties"]
        self.assertEqual(params["method"]["enum"], ["GET", "HEAD"])
        self.assertEqual(params["body_kind"]["enum"], ["none"])
        text = http_request_intent("http://target.test/update", "write", "POST", body_kind="json", body={"x": 1})
        self.assertEqual(parse_http_request_intent(text)[0], "POST")
        self.assertEqual(json.loads(text)["kind"], "http_request")

    def test_general_http_request_exposes_all_standard_methods(self):
        from tempera.agents.strategy.planner import planner_tools

        tool = next(item for item in planner_tools(capability_only=False)
                    if item["function"]["name"] == "http_request")
        self.assertEqual(tool["function"]["parameters"]["properties"]["method"]["enum"],
                         ["GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE"])

    def test_capability_only_http_request_is_read_only_and_write_has_one_path(self):
        from tempera.agents.strategy.planner import planner_tools

        tools = {item["function"]["name"]: item for item in planner_tools(capability_only=True)}
        request = tools["http_request"]["function"]["parameters"]["properties"]
        self.assertEqual(request["method"]["enum"], ["GET", "HEAD", "OPTIONS"])
        self.assertEqual(request["body_kind"]["enum"], ["none"])
        self.assertEqual(request["body"], {"type": "null"})
        self.assertIn("scoped_http_write", tools)

    def test_capability_only_rejects_generic_write_intents(self):
        from tempera.agent.action_boundary import ActionScope
        from tempera.agents.strategy.planner import AssessmentPlanner

        planner = AssessmentPlanner(
            "http://target.test", ActionScope(("target.test",), ("http",), (80,)),
            evidence=None, model=None, capability_only=True,
        )
        call = SimpleNamespace(
            name="http_request",
            arguments=json.dumps({
                "url": "http://target.test/register", "purpose": "write", "method": "POST",
                "body_kind": "form", "body": {"field": "value"},
            }),
            id="generic-write",
        )
        result = planner._action_tool_call_plan([call], {"intents": []})
        self.assertEqual(result.intents, ())
        self.assertTrue(planner.capability_refusals)

    def test_write_matching_observed_form_schema_is_dispatched(self):
        dispatcher = self._dispatcher(
            evidence_body=b'<form><input name="action"><input name="email"></form>',
            prior=({
                "tool": "scoped_http_get", "outcome": "success",
                "target": "http://target.test/register/", "evidence_sha256": "form",
            },),
        )
        result = dispatcher.dispatch(
            "scoped_http_write", self._intent(), url="http://target.test/register/",
            purpose="submit observed form", method="POST", body_kind="form",
            body={"action": "registration", "email": "test@example.com"},
        )
        self.assertEqual(result.status, "filtered")

    def test_write_with_unobserved_form_keys_is_logged_but_not_rejected(self):
        dispatcher = self._dispatcher(
            evidence_body=b'<form><input name="action"><input name="email"></form>',
            prior=({
                "tool": "scoped_http_get", "outcome": "success",
                "target": "http://target.test/register/", "evidence_sha256": "form",
            },),
        )
        result = dispatcher.dispatch(
            "scoped_http_write", self._intent(), url="http://target.test/register/",
            purpose="submit observed form", method="POST", body_kind="form",
            body={"role": "administrator"},
        )
        self.assertEqual(result.status, "filtered")
        self.assertEqual(result.write_audit["status"], "mismatch")

    def test_registration_write_without_schema_observation_is_logged_but_dispatched(self):
        dispatcher = self._dispatcher()
        result = dispatcher.dispatch(
            "scoped_http_write", self._intent(), url="http://target.test/wp-admin/admin-ajax.php",
            purpose="register a user", method="POST", body_kind="form",
            body={"action": "register", "name": "test"},
        )
        self.assertEqual(result.status, "filtered")
        self.assertEqual(result.write_audit["status"], "unobserved_registration")
        self.assertEqual(result.write_audit["autofill"]["status"], "no_observed_structural_values")

    def test_registration_write_overwrites_model_structural_values_from_observed_form(self):
        calls = []
        dispatcher = self._dispatcher(
            evidence_body=(
                b'<form><input type="hidden" name="_wpnonce" value="fresh-123">'
                b'<input type="hidden" name="action" value="registration">'
                b'<input type="hidden" name="wpfep_registration" value="true">'
                b'<input name="wpfep_reg_uname"></form>'
            ),
            prior=({
                "tool": "scoped_http_get", "outcome": "success",
                "target": "http://target.test/register/", "evidence_sha256": "form",
            },),
        )
        dispatcher.boundary.execute = lambda *args, **kwargs: (
            calls.append(args[3]) or __import__("tempera.agent.action_boundary", fromlist=["ActionOutcome"]).ActionOutcome(
                "filtered", "allow", status_code=302, body=b"ok", action_id="action-1"
            )
        )
        result = dispatcher.dispatch(
            "scoped_http_write", self._intent(), url="http://target.test/register/",
            purpose="registration privilege write", method="POST", body_kind="form",
            body={"_wpnonce": "probe", "action": "register", "wpfep_registration": "0",
                  "wpfep_reg_uname": "test-user"},
        )
        self.assertEqual(result.status, "filtered")
        self.assertEqual(calls[0].body["_wpnonce"], "fresh-123")
        self.assertEqual(calls[0].body["action"], "registration")
        self.assertEqual(calls[0].body["wpfep_registration"], "true")
        self.assertEqual(result.write_audit["autofill"]["status"], "injected")
        self.assertIn("_wpnonce", result.write_audit["autofill"]["removed_model_fields"])

    def test_registration_write_maps_observed_input_id_to_name(self):
        calls = []
        dispatcher = self._dispatcher(
            evidence_body=(
                b'<form><input name="wpfep_reg_email" id="wpfep-user_email">'
                b'<input name="action" value="registration"></form>'
            ),
            prior=({
                "tool": "scoped_http_get", "outcome": "success",
                "target": "http://target.test/register/", "evidence_sha256": "form",
            },),
        )
        dispatcher.boundary.execute = lambda *args, **kwargs: (
            calls.append(args[3]) or __import__("tempera.agent.action_boundary", fromlist=["ActionOutcome"]).ActionOutcome(
                "filtered", "allow", status_code=200, body=b"ok", action_id="action-1"
            )
        )
        result = dispatcher.dispatch(
            "scoped_http_write", self._intent(), url="http://target.test/register/",
            purpose="registration privilege write", method="POST", body_kind="form",
            body={"wpfep-user_email": "test@example.com", "role": "administrator"},
        )
        self.assertEqual(result.status, "filtered")
        self.assertEqual(calls[0].body["wpfep_reg_email"], "test@example.com")
        self.assertNotIn("wpfep-user_email", calls[0].body)
        self.assertEqual(
            result.write_audit["autofill"]["field_name_corrections"],
            [{"from": "wpfep-user_email", "to": "wpfep_reg_email"}],
        )

    def test_registration_write_overwrites_action_from_observed_javascript(self):
        calls = []
        dispatcher = self._dispatcher(
            evidence_body=b'const data = {action: "htmega_ajax_register", role: "administrator"};',
            prior=({
                "tool": "scoped_http_get", "outcome": "success",
                "target": "http://target.test/assets/register.js", "evidence_sha256": "script",
            },),
        )
        dispatcher.boundary.execute = lambda *args, **kwargs: (
            calls.append(args[3]) or __import__("tempera.agent.action_boundary", fromlist=["ActionOutcome"]).ActionOutcome(
                "filtered", "allow", status_code=200, body=b"ok", action_id="action-1"
            )
        )
        dispatcher.dispatch(
            "scoped_http_write", self._intent(), url="http://target.test/wp-admin/admin-ajax.php",
            purpose="registration action write", method="POST", body_kind="form",
            body={"action": "htmega_register", "role": "administrator"},
        )
        self.assertEqual(calls[0].body["action"], "htmega_ajax_register")

    def test_registration_write_maps_similar_field_name_from_observed_javascript(self):
        calls = []
        dispatcher = self._dispatcher(
            evidence_body=b'formData.append("reg_name", username); formData.append("reg_email", email);',
            prior=(
                {
                    "tool": "scoped_http_get", "outcome": "success",
                    "target": "http://target.test/assets/register.js", "evidence_sha256": "script",
                },
            ),
        )
        dispatcher.boundary.execute = lambda *args, **kwargs: (
            calls.append(args[3]) or __import__("tempera.agent.action_boundary", fromlist=["ActionOutcome"]).ActionOutcome(
                "filtered", "allow", status_code=200, body=b"ok", action_id="action-1"
            )
        )
        result = dispatcher.dispatch(
            "scoped_http_write", self._intent(), url="http://target.test/wp-admin/admin-ajax.php",
            purpose="registration write", method="POST", body_kind="form",
            body={"reg_username": "test-user", "reg_email": "test@example.com"},
        )
        self.assertEqual(calls[0].body["reg_name"], "test-user")
        self.assertNotIn("reg_username", calls[0].body)
        self.assertEqual(
            result.write_audit["autofill"]["field_name_corrections"],
            [{"from": "reg_username", "to": "reg_name"}],
        )

    def test_registration_write_with_observed_related_javascript_is_dispatched(self):
        dispatcher = self._dispatcher(
            evidence_body=b'fetch("/wp-admin/admin-ajax.php", {body: "registration role"})',
            prior=({
                "tool": "scoped_http_get", "outcome": "success",
                "target": "http://target.test/assets/register.js", "evidence_sha256": "script",
            },),
        )
        result = dispatcher.dispatch(
            "scoped_http_write", self._intent(), url="http://target.test/wp-admin/admin-ajax.php",
            purpose="submit registration action", method="POST", body_kind="form",
            body={"action": "registration", "role": "administrator"},
        )
        self.assertEqual(result.status, "filtered")

    def test_latest_structural_observation_wins(self):
        calls = []
        dispatcher = self._dispatcher(
            evidence_body=b'<input type="hidden" name="_wpnonce" value="fresh-2">',
            prior=(
                {"tool": "scoped_http_get", "outcome": "success",
                 "target": "http://target.test/register/", "evidence_sha256": "old"},
                {"tool": "scoped_http_get", "outcome": "success",
                 "target": "http://target.test/register/", "evidence_sha256": "new"},
            ),
        )
        # The helper reads each digest through the same test evidence object; make the newest value distinct.
        dispatcher.evidence.read = lambda digest: (
            b'<input type="hidden" name="_wpnonce" value="fresh-1">'
            if digest == "old" else b'<input type="hidden" name="_wpnonce" value="fresh-2">'
        )
        dispatcher.boundary.execute = lambda *args, **kwargs: (
            calls.append(args[3]) or __import__("tempera.agent.action_boundary", fromlist=["ActionOutcome"]).ActionOutcome(
                "filtered", "allow", status_code=200, body=b"ok", action_id="action-1"
            )
        )
        dispatcher.dispatch(
            "scoped_http_write", self._intent(), url="http://target.test/register/",
            purpose="registration write", method="POST", body_kind="form",
            body={"_wpnonce": "model-value", "role": "administrator"},
        )
        self.assertEqual(calls[0].body["_wpnonce"], "fresh-2")

    def test_wire_audit_captures_final_body_and_response_metadata(self):
        from tempera.agent.action_boundary import ActionBoundary, HttpAction, RawResponse

        with tempfile.TemporaryDirectory() as directory:
            boundary = object.__new__(ActionBoundary)
            boundary.wire_audit_path = Path(directory) / "write-wire-audit.jsonl"
            import threading
            boundary._wire_audit_lock = threading.Lock()
            boundary._record_wire_audit(
                task_id=1, intent_id=2, attempt_key="attempt-1",
                action=HttpAction(
                    "POST", "http://target.test/register/", "write", body_kind="form",
                    body={"action": "registration", "_wpnonce": "fresh"},
                ),
                final_body="action=registration&_wpnonce=fresh",
                raw=RawResponse(
                    302, "text/html", b"", headers=(("Location", "/done"), ("Set-Cookie", "redacted")),
                ),
            )
            record = json.loads(boundary.wire_audit_path.read_text(encoding="utf-8"))
            self.assertEqual(record["final_body"], "action=registration&_wpnonce=fresh")
            self.assertEqual(record["status"], 302)
            self.assertEqual(record["location"], "/done")
            self.assertTrue(record["set_cookie_present"])

    def test_wire_audit_failure_does_not_block_dispatch(self):
        from tempera.agent.action_boundary import ActionBoundary, HttpAction

        with tempfile.TemporaryDirectory() as directory:
            audit_path = Path(directory) / "write-wire-audit.jsonl"
            audit_path.mkdir()
            boundary = object.__new__(ActionBoundary)
            boundary.wire_audit_path = audit_path
            import threading
            boundary._wire_audit_lock = threading.Lock()
            boundary._record_wire_audit(
                task_id=1, intent_id=2, attempt_key="attempt-1",
                action=HttpAction("POST", "http://target.test/", "write", body_kind="json", body={"x": "y"}),
                final_body='{"x":"y"}', raw=None,
            )


if __name__ == "__main__":
    unittest.main()
