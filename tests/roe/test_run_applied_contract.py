"""GET /api/runs/{id}/contract: the contract a Run was started under, apart from the Run's live state."""
import unittest

from fastapi.testclient import TestClient

from tests.roe.test_roe_impact_policy_page import POLICY, save
from tests.roe.test_run_contract_preview import REQUEST, load_app


class AppliedContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app, restore = load_app(gate=False)
        cls.addClassCleanup(restore)
        cls.client = TestClient(cls.app.app, base_url="http://localhost")
        cls.addClassCleanup(cls.client.close)

    def approved_roe(self, policy):
        row = self.client.post("/api/roe", json=save({"impact_policy": policy})).json()
        return self.client.post(f"/api/roe/{row['id']}/approve", json={"approved_by": "operator"}).json()

    def draft(self, **extra):
        response = self.client.post("/api/runs/draft", json={**REQUEST, **extra})
        self.assertEqual(response.status_code, 202, response.text)
        return response.json()["run_id"]

    def test_it_is_the_contract_that_was_previewed(self):
        row = self.approved_roe({**POLICY, "system_changes": "deny"})
        shown = self.client.post("/api/runs/contract-preview", json={**REQUEST, "roe_id": row["id"]}).json()
        applied = self.client.get(f"/api/runs/{self.draft(roe_id=row['id'])}/contract").json()
        self.assertTrue(applied["available"])
        self.assertEqual(applied["source"], "agent-config.json")
        for key in ("target", "scope", "runtime", "budgets"):
            self.assertEqual(applied[key], shown[key], key)
        self.assertEqual(applied["goal"]["goals"], shown["goal"]["goals"])
        self.assertEqual(applied["goal"]["objectives"], shown["goal"]["objectives"])
        self.assertEqual(applied["roe"]["policy_hash"], shown["roe"]["policy_hash"])
        self.assertEqual(applied["roe"]["impact_policy"], shown["roe"]["impact_policy"])
        self.assertEqual(applied["roe"]["impact_policy"]["not_enforced_set"], ["system_changes"])

    def test_a_policy_edited_after_the_start_does_not_change_the_runs_contract(self):
        row = self.approved_roe(POLICY)
        run_id = self.draft(roe_id=row["id"])
        before = self.client.get(f"/api/runs/{run_id}/contract").json()["roe"]
        edited = {**POLICY, "data_integrity": "allow"}
        self.assertEqual(self.client.put(f"/api/roe/{row['id']}", json=save({"impact_policy": edited})).status_code, 409)
        newer = self.client.post("/api/roe", json=save({"impact_policy": edited})).json()
        self.client.post(f"/api/roe/{newer['id']}/approve", json={"approved_by": "operator"})
        after = self.client.get(f"/api/runs/{run_id}/contract").json()["roe"]
        self.assertEqual(after, before)
        self.assertEqual(after["impact_policy"]["categories"]["data_integrity"]["decision"], "deny")

    def test_a_run_without_a_roe_has_none_and_no_secret_is_returned(self):
        shown = self.client.get(f"/api/runs/{self.draft(provider_api_key='a-secret-key-1234')}/contract")
        self.assertIsNone(shown.json()["roe"])
        self.assertNotIn("a-secret-key-1234", shown.text)

    def test_a_run_without_an_agent_config_says_so(self):
        run_dir = self.app.orchestrator.runs_dir / ("0" * 32)
        run_dir.mkdir(parents=True)
        self.assertEqual(self.client.get(f"/api/runs/{'0' * 32}/contract").json(), {"available": False, "reason": "no_agent_config"})


if __name__ == "__main__":
    unittest.main()
