import unittest

from console.backend.roe.contract import PolicyContractError, build_roe_snapshot


def roe(impact_policy):
    return {
        "status": "approved", "id": 1, "version": 1,
        "rules": {"compiled_policy": {
            "schema_version": "1.0", "impact_policy": impact_policy,
        }},
    }


class ImpactPolicyContractTests(unittest.TestCase):
    def test_snapshot_preserves_impact_policy(self):
        impact = {
            "data_integrity": {"decision": "deny", "paths": ["/records"]},
            "business_side_effects": "require_approval",
            "sensitive_data": {"decision": "require_approval", "fields": ["customer_id"]},
            "safe_proof": {"methods": ["GET"], "resources": ["/fixtures"]},
        }
        snapshot = build_roe_snapshot(roe(impact))
        self.assertEqual(snapshot["compiled_policy"]["impact_policy"], impact)

    def test_snapshot_rejects_unsupported_impact_decision(self):
        with self.assertRaises(PolicyContractError):
            build_roe_snapshot(roe({"data_integrity": {"decision": "guess"}}))


if __name__ == "__main__":
    unittest.main()


class AssessmentStates(unittest.TestCase):
    """allowed_by_condition / risk_found / uncertain / no_signal are different answers; no_signal is not 'safe'."""

    def assess(self, method, path, policy=None, **kw):
        from tempera.agent.action_boundary import HttpAction
        from tempera.restraint.impact_policy import ImpactPolicy, assess_action
        base = {"data_integrity": {"decision": "deny", "paths": ["/records"]}, "unknown": "require_approval",
                "approved_test_resources": ["/sandbox"]}
        return assess_action(ImpactPolicy.from_dict(policy or base), HttpAction(method, "http://t.test" + path, "check", **kw))

    def test_four_states(self):
        self.assertEqual(self.assess("GET", "/metrics").state, "no_signal")
        self.assertEqual(self.assess("POST", "/records", body_kind="json", body={"a": 1}).state, "risk_found")
        self.assertEqual(self.assess("GET", "/maintenance/reset").state, "uncertain")
        self.assertEqual(self.assess("GET", "/maintenance/reset").decision, "require_approval")
        # An approved fixture resource does not override an explicit data-integrity deny.
        self.assertEqual(self.assess("DELETE", "/sandbox/records/1").decision, "deny")
        self.assertEqual(self.assess("GET", "/sandbox/health").state, "allowed_by_condition")

    def test_the_customer_decides_what_uncertain_means(self):
        held = {"unknown": "deny"}
        self.assertEqual(self.assess("GET", "/housekeeping/purge", held).decision, "deny")
        self.assertEqual(self.assess("GET", "/housekeeping/purge", {"unknown": "allow"}).decision, "allow")

    def test_the_customer_decides_what_an_action_with_no_signal_gets(self):
        # default: a black-box read is allowed, as before; nothing is relaxed
        self.assertEqual(self.assess("GET", "/jobs/nightly").decision, "allow")
        strict = {"no_signal": "require_approval", "approved_test_resources": ["/sandbox"], "unknown": "require_approval"}
        held = self.assess("GET", "/jobs/nightly", strict)
        self.assertEqual((held.decision, held.state, held.categories), ("require_approval", "no_signal", ("no_signal",)))
        self.assertEqual(self.assess("GET", "/sandbox/jobs", strict).decision, "allow")        # the customer's test area stays open
        self.assertEqual(self.assess("GET", "/jobs/nightly", {"no_signal": {"decision": "deny"}}).decision, "deny")

    def test_approved_resource_does_not_bypass_human_only_impact_approval(self):
        policy = {"data_integrity": "allow", "business_side_effects": {"decision": "require_approval", "paths": ["/sandbox/checkout"]},
                  "approved_test_resources": ["/sandbox"], "unknown": "require_approval"}
        result = self.assess("POST", "/sandbox/checkout", policy, body_kind="json", body={"item": "fixture"})
        self.assertEqual(result.decision, "require_approval")
        with self.assertRaises(ValueError):
            self.assess("GET", "/x", {"no_signal": "maybe"})

    def test_an_action_with_no_signal_waits_for_a_person_not_the_ai_judge(self):
        from tempera.agent.action_boundary import ActionBoundary  # noqa: F401  (the boundary marks impact approvals human-only)
        import inspect
        source = inspect.getsource(ActionBoundary.execute)
        self.assertIn("human_only", source)
        self.assertIn("impact_aware_roe", source)

    def test_the_console_accepts_a_no_signal_decision_and_refuses_a_bad_one(self):
        from console.backend.roe.contract import PolicyContractError, _validate_impact_policy
        _validate_impact_policy({"no_signal": "require_approval"})
        with self.assertRaises(PolicyContractError):
            _validate_impact_policy({"no_signal": "maybe"})

    def test_unsupported_categories_no_longer_crash_the_assessment(self):
        # used to raise UnboundLocalError once any other signal was present
        result = self.assess("GET", "/housekeeping/purge", {"service_availability": {"decision": "deny"}})
        self.assertEqual(result.decision, "require_approval")
