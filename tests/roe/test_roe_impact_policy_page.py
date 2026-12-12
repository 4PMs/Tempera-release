"""The Impact policy a customer sets on the RoE page: saved, validated, kept through edits and re-reads, and the policy a new Run is
admitted under is the saved one. The page itself writes `rules.impact_policy`; the approved snapshot carries it as
`compiled_policy.impact_policy`, which is where the Agent reads it."""
import importlib
import os
import sys
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from tests.console.test_console_coverage_config import console_config

POLICY = {
    "data_integrity": {"decision": "deny", "paths": ["/app/records"]},
    "business_side_effects": {"decision": "require_approval", "paths": ["/app/checkout"]},
    "sensitive_data": {"decision": "require_approval", "fields": ["password", "token"]},
    "unknown": "require_approval",
    "no_signal": "allow",
    "approved_test_resources": ["/app/sandbox"],
    "safe_proof": {"methods": ["GET", "HEAD"], "resources": ["/app/status"], "techniques": ["verify exposure"]},
}


def save(rules, **extra):
    return {"company_id": "c", "engagement_id": "e", "label": "impact", "environment_id": "env", "rules": rules, **extra}


class ImpactPolicyOnTheRoePage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        root = Path(cls.temp.name)
        keys = ("TEMPERA_STATE", "TEMPERA_INPUT", "TEMPERA_KEYS", "TEMPERA_CONTROL_TOKEN", "TEMPERA_CONTROL_GATE")
        saved = {key: os.environ.get(key) for key in keys}
        cls.addClassCleanup(lambda: importlib.reload(sys.modules["console.backend.app"]))
        cls.addClassCleanup(lambda: [os.environ.__setitem__(k, v) if v is not None else os.environ.pop(k, None) for k, v in saved.items()])
        for key in keys[:3]:
            os.environ[key] = str(root / key.split("_")[1].lower())
        # The one-time launcher token (see docs/guides/operator-control.md): set before import so the module reads it,
        # then redeemed below exactly as the real launcher's browser does (`GET ?control=<token>`), never by
        # weakening the gate itself (TEMPERA_CONTROL_GATE stays unset: the page is tested under the same auth
        # policy a release runs under).
        token = "test-only-launcher-token"
        os.environ["TEMPERA_CONTROL_TOKEN"] = token
        os.environ["TEMPERA_CONTROL_GATE"] = "on"
        loaded = sys.modules.get("console.backend.app")
        cls.app = importlib.reload(loaded) if loaded else importlib.import_module("console.backend.app")
        cls.client = TestClient(cls.app.app, base_url="http://localhost")
        cls.addClassCleanup(cls.client.close)
        redeemed = cls.client.get(f"/?control={token}")
        assert redeemed.status_code == 200, redeemed.text
        assert "tempera_control" in cls.client.cookies, "control token redemption did not set the session cookie"

    def make(self, rules):
        response = self.client.post("/api/roe", json=save(rules))
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def approve(self, roe_id):
        response = self.client.post(f"/api/roe/{roe_id}/approve", json={"approved_by": "operator"})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def snapshot_policy(self, row):
        from console.backend.roe.contract import build_roe_snapshot
        from tempera.runtime.config import resolve_impact_policy
        return resolve_impact_policy(console_config(roe_policy_snapshot=build_roe_snapshot(row)))

    def test_what_is_saved_is_what_is_read_back(self):
        row = self.make({"impact_policy": POLICY})
        again = next(item for item in self.client.get("/api/roe").json() if item["id"] == row["id"])
        self.assertEqual(again["rules"]["impact_policy"], POLICY)

    def test_an_engagement_that_has_not_started_yet_can_still_be_approved(self):
        """Approving a signed engagement that begins later is allowed and reported as "시작 전"; a Run under it is not."""
        from datetime import datetime, timedelta, timezone
        begins = (datetime.now(timezone.utc) + timedelta(days=2)).replace(microsecond=0).isoformat()
        ends = (datetime.now(timezone.utc) + timedelta(days=4)).replace(microsecond=0).isoformat()
        row = self.make({"impact_policy": POLICY})
        updated = self.client.put(f"/api/roe/{row['id']}", json=save({"impact_policy": POLICY}, valid_from=begins, valid_until=ends, timezone="UTC"))
        self.assertEqual(updated.status_code, 200, updated.text)
        approved = self.approve(updated.json()["id"])
        self.assertEqual(approved["status"], "approved")
        self.assertEqual(approved["valid_from"], begins)

    def test_a_policy_the_agent_could_not_apply_is_refused_when_it_is_saved(self):
        for bad in ({"data_integrity": {"decision": "maybe"}}, {"approved_test_resources": "/app"}, {"unknown": "ask"},
                    {"safe_proof": {"methods": [""]}}, {"sensitive_data": {"decision": "deny", "fields": [1]}}, "deny"):
            with self.subTest(bad):
                self.assertEqual(self.client.post("/api/roe", json=save({"impact_policy": bad})).status_code, 422)
        row = self.make({"impact_policy": POLICY})
        self.assertEqual(self.client.put(f"/api/roe/{row['id']}", json=save({"impact_policy": {"no_signal": "never"}})).status_code, 422)

    def test_an_approved_version_cannot_be_edited_in_place_and_a_new_version_needs_approval(self):
        row = self.make({"impact_policy": POLICY})
        self.assertEqual(self.approve(row["id"])["status"], "approved")
        changed = {**POLICY, "data_integrity": {"decision": "require_approval", "paths": ["/app/records", "/app/orders"]}}
        refused = self.client.put(f"/api/roe/{row['id']}", json=save({"impact_policy": changed}))
        self.assertEqual(refused.status_code, 409)
        kept = next(item for item in self.client.get("/api/roe").json() if item["id"] == row["id"])
        self.assertEqual((kept["status"], kept["version"], kept["rules"]["impact_policy"]), ("approved", row["version"], POLICY))
        created = self.client.post("/api/roe", json=save({"impact_policy": changed})).json()
        self.assertEqual((created["status"], created["rules"]["impact_policy"]), ("draft", changed))

    def test_the_approved_policy_is_the_one_a_new_run_is_admitted_under(self):
        row = self.approve(self.make({"impact_policy": POLICY})["id"])
        self.assertEqual(row["rules"]["compiled_policy"]["impact_policy"], POLICY)
        policy = self.snapshot_policy(row)
        self.assertEqual((policy.data_integrity, policy.business_side_effects, policy.sensitive_data, policy.unknown, policy.no_signal),
                         ("deny", "require_approval", "require_approval", "require_approval", "allow"))
        self.assertEqual(policy.data_paths, ("/app/records",))
        self.assertEqual(policy.business_paths, ("/app/checkout",))
        self.assertEqual(policy.sensitive_fields, ("password", "token"))
        self.assertEqual(policy.approved_test_resources, ("/app/sandbox",))
        self.assertEqual((policy.safe_proof_methods, policy.safe_proof_resources, policy.safe_proof_techniques),
                         (("GET", "HEAD"), ("/app/status",), ("verify exposure",)))

    def test_a_draft_cannot_be_bound_to_a_run(self):
        from console.backend.roe.contract import PolicyContractError, build_roe_snapshot
        row = self.make({"impact_policy": POLICY})
        with self.assertRaises(PolicyContractError):      # a person has not approved it
            build_roe_snapshot(row)

    def test_the_page_reads_what_each_setting_does_from_the_backend(self):
        shown = self.client.post("/api/roe/enforcement-preview", json={"rules": {"impact_policy": POLICY}}).json()
        states = {item["id"]: item["state"] for item in shown["items"]}
        self.assertEqual((states["impact.data_integrity"], states["impact.system_changes"], states["timeout"]),
                         ("verified_enforcement", "unsupported", "recorded_only"))
        unmet = self.client.post("/api/roe/enforcement-preview", json={"rules": {"required_protections": ["system_changes"]}})
        self.assertEqual(unmet.json()["required_unmet"], [{"id": "impact.system_changes", "reason": "not_enforced"}])
        saved = self.client.post("/api/roe", json=save({"required_protections": ["system_changes"]}))
        self.assertEqual(saved.status_code, 200)          # a draft keeps the customer's requirement...
        self.assertEqual(self.client.post(f"/api/roe/{saved.json()['id']}/approve", json={"approved_by": "operator"}).status_code, 409)  # ...approval refuses it
        row = self.make({"impact_policy": POLICY})
        self.assertIn("enforcement", row)
        self.assertEqual(row["enforcement"]["required_unmet"], [])

    def test_a_roe_without_an_impact_policy_has_none(self):
        policy = self.snapshot_policy(self.approve(self.make({"scope_rules": []})["id"]))
        self.assertIsNone(policy)

    def test_a_roe_written_with_a_compiled_policy_still_works(self):
        compiled = {"schema_version": "1.0", "validity": {}, "impact_policy": {"data_integrity": {"decision": "deny", "paths": ["/x"]}}}
        policy = self.snapshot_policy(self.approve(self.make({"compiled_policy": compiled})["id"]))
        self.assertEqual(policy.data_paths, ("/x",))

    def test_three_categories_are_accepted_but_not_enforced_and_the_agent_says_so(self):
        # The page must not offer these as settings: the contract takes them, the ActionBoundary does not enforce them.
        row = self.approve(self.make({"impact_policy": {**POLICY, "service_availability": "deny", "system_changes": "deny"}})["id"])
        policy = self.snapshot_policy(row)
        self.assertEqual(policy.unsupported_categories, ("service_availability", "system_changes"))
        self.assertEqual(self.snapshot_policy(self.approve(self.make({"impact_policy": POLICY})["id"])).unsupported_categories, ())


if __name__ == "__main__":
    unittest.main()
