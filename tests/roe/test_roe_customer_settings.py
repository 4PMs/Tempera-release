"""What a customer sets on the RoE page besides Impact reaches the Run, and what cannot be enforced is said so before a Run starts:
targets can only be narrowed, testing areas become the Run's objectives, a mandatory protection the Runtime cannot apply is refused,
and each setting reports whether it is enforced, unverified, recorded only or unsupported."""
import unittest

from console.backend import app as console_app
from console.backend.roe import contract
from console.backend.roe.contract import PolicyContractError, build_roe_snapshot


def approved(rules, **extra):
    rules = {"compiled_policy": {"schema_version": "1.0", "validity": {}, **{k: v for k, v in rules.items() if k != "compiled_policy"}}, **rules}
    return {"id": 1, "version": 1, "status": "approved", "environment_id": "env", "company_id": "c", "engagement_id": "e", "rules": rules, **extra}


SCOPE = [{"selector_type": "domain", "value": "shop.example.com", "access_level": "active_test", "include_subdomains": True},
         {"selector_type": "url", "value": "https://shop.example.com/admin", "access_level": "excluded", "include_subdomains": False}]


class RunScope(unittest.TestCase):
    def snapshot(self, scope=SCOPE):
        return build_roe_snapshot(approved({"scope_rules": scope}))

    def test_a_run_may_narrow_the_approved_targets(self):
        contract.validate_run_scope(self.snapshot(), ["https://shop.example.com/app", "https://api.shop.example.com"])

    def test_a_run_cannot_add_a_target_or_enter_an_exclusion(self):
        for url in ("https://other.example.org", "https://shop.example.com/admin/users"):
            with self.assertRaises(PolicyContractError, msg=url):
                contract.validate_run_scope(self.snapshot(), [url])

    def test_a_roe_with_no_named_target_keeps_the_legacy_behavior(self):
        contract.validate_run_scope(self.snapshot([{"selector_type": "domain", "value": "", "access_level": "active_test"}]), ["http://anything"])

    def test_the_admission_refuses_a_target_outside_the_approved_scope(self):
        payload = {"target_url": "https://other.example.org"}
        with self.assertRaises(PolicyContractError):
            contract.validate_run_scope(self.snapshot(), [payload["target_url"]])


class TestingAreas(unittest.TestCase):
    def test_areas_become_the_runs_objectives_only_when_the_run_names_none(self):
        snapshot = build_roe_snapshot(approved({"objective_scope": {"areas": ["authentication", "business_logic"], "extra": ["Check password reset"],
                                                                     "excluded": ["Load testing"]}}))
        payload = {}
        console_app._apply_roe_defaults(payload, snapshot)
        self.assertEqual([item["goal"] for item in payload["objectives"]], ["Assess Authentication", "Assess Business Logic", "Check password reset"])
        self.assertEqual(payload["excluded_actions"], ["Load testing"])
        named = {"objectives": [{"goal": "mine"}]}
        console_app._apply_roe_defaults(named, snapshot)
        self.assertEqual(named["objectives"], [{"goal": "mine"}])

    def test_a_roe_without_areas_changes_nothing(self):
        payload = {"max_requests_per_second": 5}
        console_app._apply_roe_defaults(payload, build_roe_snapshot(approved({})))
        self.assertEqual(payload, {"max_requests_per_second": 5})

    def test_the_page_shape_of_excluded_areas_and_forbidden_techniques_reaches_the_run(self):
        scope = {"forbidden_techniques": ["sqli", "brute_force"], "excluded": "결제\n관리자 페이지"}
        contract.validate_objective_scope(scope)
        payload = {}
        console_app._apply_roe_defaults(payload, build_roe_snapshot(approved({"objective_scope": scope})))
        self.assertEqual(payload["excluded_actions"], ["결제", "관리자 페이지", "attempt SQL injection", "attempt brute force"])
        self.assertNotIn("objectives", payload)
        with self.assertRaises(PolicyContractError):
            contract.validate_objective_scope({"forbidden_techniques": ["everything"]})

    def test_an_unknown_area_is_refused(self):
        with self.assertRaises(PolicyContractError):
            contract.validate_objective_scope({"areas": ["everything"]})


class RateCeiling(unittest.TestCase):
    def test_the_stricter_of_the_roe_and_the_run_applies(self):
        snapshot = build_roe_snapshot(approved({"operational_limits": {"requests_per_second": 10}}))
        for requested, expected in ((None, 10), (50, 10), (3, 3)):
            payload = {} if requested is None else {"max_requests_per_second": requested}
            console_app._apply_roe_defaults(payload, snapshot)
            self.assertEqual(payload["max_requests_per_second"], expected)


class RequiredProtections(unittest.TestCase):
    def test_a_protection_the_runtime_cannot_enforce_is_refused_at_save_and_at_admission(self):
        with self.assertRaises(PolicyContractError):
            contract.validate_required_protections(["system_changes"])
        with self.assertRaises(PolicyContractError):
            build_roe_snapshot(approved({"required_protections": ["service_availability"]}))

    def test_an_enforced_protection_is_accepted(self):
        contract.validate_required_protections(["data_integrity", "sensitive_data"])


class EnforcementReport(unittest.TestCase):
    def states(self, rules):
        return {item["id"]: item["state"] for item in contract.describe_enforcement(rules)["items"]}

    def test_every_setting_has_one_of_the_four_states(self):
        for item in contract.describe_enforcement({})["items"]:
            self.assertIn(item["state"], contract.ENFORCEMENT_STATES)

    def test_external_ai_choice_is_recorded_only(self):
        report = contract.describe_enforcement({"data_policy": {"external_ai": "forbidden"}})
        item = next(i for i in report["items"] if i["id"] == "external_ai")
        self.assertEqual((item["state"], item["configured"]), ("recorded_only", True))

    def test_what_the_runtime_does_not_apply_is_not_reported_as_enforced(self):
        states = self.states({})
        for key in ("impact.service_availability", "impact.residual_changes", "impact.system_changes"):
            self.assertEqual(states[key], "unsupported")
        for key in ("timeout", "run_window", "source_ips", "stop_conditions", "test_credentials", "approval_contacts"):
            self.assertEqual(states[key], "recorded_only", key)
        self.assertEqual(states["impact.data_integrity"], "verified_enforcement")
        self.assertEqual(states["objective_exclusions"], "verification_required")

    def test_unmet_required_protections_are_listed(self):
        report = contract.describe_enforcement({"required_protections": ["data_integrity", "system_changes"]})
        self.assertEqual(report["required_unmet"], [{"id": "impact.system_changes", "reason": "not_enforced"}])


if __name__ == "__main__":
    unittest.main()
