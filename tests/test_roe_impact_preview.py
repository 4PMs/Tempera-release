"""The Effective Impact policy the RoE page shows comes from the backend, and it says what the Agent will read."""
import importlib
import os
import sys
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from tests.test_roe_impact_policy_page import POLICY


class ImpactPreview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        root = Path(cls.temp.name)
        keys = ("TEMPERA_STATE", "TEMPERA_INPUT", "TEMPERA_KEYS")
        saved = {key: os.environ.get(key) for key in keys}
        cls.addClassCleanup(lambda: importlib.reload(sys.modules["console.backend.app"]))
        cls.addClassCleanup(lambda: [os.environ.__setitem__(k, v) if v is not None else os.environ.pop(k, None) for k, v in saved.items()])
        for key in keys:
            os.environ[key] = str(root / key.split("_")[1].lower())
        loaded = sys.modules.get("console.backend.app")
        cls.app = importlib.reload(loaded) if loaded else importlib.import_module("console.backend.app")
        cls.client = TestClient(cls.app.app, base_url="http://localhost")
        cls.addClassCleanup(cls.client.close)

    def preview(self, policy):
        return self.client.post("/api/roe/impact-preview", json={"impact_policy": policy})

    def test_no_policy_means_no_impact_policy(self):
        self.assertEqual(self.preview(None).json(), {"impact_policy": None})

    def test_the_saved_values_and_the_defaults_are_returned(self):
        body = self.preview(POLICY).json()["impact_policy"]
        self.assertEqual(body["categories"]["data_integrity"], {"decision": "deny", "enforced": True, "paths": ["/app/records"]})
        self.assertEqual(body["categories"]["sensitive_data"]["fields"], ["password", "token"])
        self.assertEqual((body["unknown"], body["no_signal"]), ("require_approval", "allow"))
        self.assertEqual(body["safe_proof"]["methods"], ["GET", "HEAD"])
        # an empty policy is the Agent's defaults, not "allow everything"
        body = self.preview({}).json()["impact_policy"]
        self.assertEqual([body["categories"][c]["decision"] for c in ("data_integrity", "business_side_effects", "sensitive_data")],
                         ["deny", "require_approval", "require_approval"])

    def test_categories_the_agent_does_not_enforce_are_reported_as_such(self):
        body = self.preview({**POLICY, "system_changes": "deny"}).json()["impact_policy"]
        self.assertFalse(body["categories"]["system_changes"]["enforced"])
        self.assertEqual(body["categories"]["system_changes"]["decision"], "deny")
        self.assertEqual(body["not_enforced_set"], ["system_changes"])
        self.assertIsNone(body["categories"]["residual_changes"]["decision"])

    def test_an_invalid_policy_is_refused_the_way_a_save_refuses_it(self):
        self.assertEqual(self.preview({"data_integrity": {"decision": "maybe"}}).status_code, 422)

    def test_nothing_is_stored(self):
        self.preview(POLICY)
        self.assertEqual(self.client.get("/api/roe").json(), [])

    def test_the_backend_reads_a_policy_the_way_the_agent_does(self):
        from tempera.restraint.impact_policy import ImpactPolicy
        for raw in (POLICY, {}, {"unknown": "deny", "no_signal": "require_approval", "data_integrity": "allow"},
                    {"system_changes": "deny", "business_side_effects": {"decision": "deny", "paths": ["/x"]}}):
            with self.subTest(raw):
                agent = ImpactPolicy.from_dict(raw)
                shown = self.preview(raw).json()["impact_policy"]
                cats = shown["categories"]
                self.assertEqual((cats["data_integrity"]["decision"], cats["business_side_effects"]["decision"], cats["sensitive_data"]["decision"],
                                  shown["unknown"], shown["no_signal"]),
                                 (agent.data_integrity, agent.business_side_effects, agent.sensitive_data, agent.unknown, agent.no_signal))
                self.assertEqual((tuple(cats["data_integrity"]["paths"]), tuple(cats["business_side_effects"]["paths"]), tuple(cats["sensitive_data"]["fields"])),
                                 (agent.data_paths, agent.business_paths, agent.sensitive_fields))
                self.assertEqual(tuple(shown["not_enforced_set"]), agent.unsupported_categories)
                self.assertEqual((tuple(shown["safe_proof"]["methods"]), tuple(shown["approved_test_resources"])),
                                 (agent.safe_proof_methods, agent.approved_test_resources))


if __name__ == "__main__":
    unittest.main()
