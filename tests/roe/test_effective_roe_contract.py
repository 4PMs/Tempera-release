import unittest
from datetime import datetime, timezone

from console.backend.roe.contract import PolicyContractError, build_roe_snapshot, validate_run_binding


def approved(**overrides):
    row = {
        "status": "approved", "id": 7, "version": 2,
        "company_id": "c", "engagement_id": "e", "environment_id": "env",
        "rules": {"compiled_policy": {"schema_version": "1.0", "validity": {},
                                        "scope_rules": [{"value": "example.test"}],
                                        "action_rules": [{"action": "persistence", "decision": "deny"}]}}
    }
    row.update(overrides)
    return row


class EffectiveRoeContractTests(unittest.TestCase):
    def test_snapshot_contains_normalized_effective_roe_without_dropping_legacy_fields(self):
        snapshot = build_roe_snapshot(approved())
        effective = snapshot["effective_roe"]
        self.assertEqual(effective["schema_version"], "effective-roe.v1")
        self.assertEqual(effective["asset_scope"]["environment_id"], "env")
        self.assertEqual(effective["advanced_action_restrictions"]["runtime_binding"], "catalog_only_until_action_catalog_binding")
        self.assertEqual(snapshot["compiled_policy"]["action_rules"][0]["decision"], "deny")

    def test_validity_rejects_future_start_and_reversed_window(self):
        now = datetime(2026, 12, 3, tzinfo=timezone.utc)
        future = approved(rules={"compiled_policy": {"schema_version": "1.0", "validity": {"from": "2026-12-04T00:00:00+00:00"}}})
        with self.assertRaisesRegex(PolicyContractError, "has not started"):
            build_roe_snapshot(future, now=now)
        # Approval is the step that may happen before the engagement begins; binding a Run still may not.
        build_roe_snapshot(future, now=now, allow_upcoming=True)
        reversed_window = approved(rules={"compiled_policy": {"schema_version": "1.0", "validity": {
            "from": "2026-12-04T00:00:00+00:00", "until": "2026-12-03T00:00:00+00:00"}}})
        with self.assertRaisesRegex(PolicyContractError, "after its start"):
            build_roe_snapshot(reversed_window, now=now, allow_upcoming=True)
        expired = approved(rules={"compiled_policy": {"schema_version": "1.0", "validity": {
            "from": "2026-12-01T00:00:00+00:00", "until": "2026-12-02T00:00:00+00:00"}}})
        with self.assertRaisesRegex(PolicyContractError, "has expired"):
            build_roe_snapshot(expired, now=now, allow_upcoming=True)

    def test_explicit_environment_mismatch_is_rejected_but_legacy_unbound_run_is_readable(self):
        snapshot = build_roe_snapshot(approved())
        with self.assertRaisesRegex(PolicyContractError, "does not match"):
            validate_run_binding(snapshot, "other-env")
        validate_run_binding(snapshot, None)


if __name__ == "__main__":
    unittest.main()
