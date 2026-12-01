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
