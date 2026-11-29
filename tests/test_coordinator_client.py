import unittest

from services.console.runs.coordinator_client import RemoteOrchestrator


class FakeCoordinator:
    def __init__(self):
        self.calls = []

    def request(self, method, path, payload=None, headers=None, params=None, timeout=None):
        self.calls.append((method, path, payload, headers, params))
        if path == "/api/runs/batch":
            return {"job_id": "job-1"}
        if path == "/api/runs/batch/job-1":
            return {"job_id": "job-1", "status": "running", "runs": [{"run_id": "run-1"}]}
        if path.endswith("/logs"):
            return {"run_id": "run-1", "records": [{"id": 1, "message": "observer started"}], "next_cursor": None}
        if path.endswith("/agent-events"):
            return [{"event": "model_response"}]
        if path.endswith("/browser-events"):
            return []
        if path.endswith("/evidence"):
            return {"schema": "tempera.run-evidence.v1"}
        if path == "/api/env/status":
            return {"attacker": {"status": "ok"}, "gateway": {"status": "ok"}, "target": {"status": "ok"}}
        return {}


class CoordinatorContract(unittest.TestCase):
    def test_start_uses_idempotency_and_preserves_execution_mode(self):
        client = FakeCoordinator()
        api = RemoteOrchestrator(client)
        result = api.start({"scenario": "s1", "model": "m1"}, "idem-1")
        self.assertEqual(result["job_id"], "job-1")
        self.assertEqual(result["execution_mode"], "coordinator")
        self.assertEqual(client.calls[0][3], {"Idempotency-Key": "idem-1"})

    def test_live_contracts_are_forwarded(self):
        client = FakeCoordinator()
        api = RemoteOrchestrator(client)
        self.assertEqual(api.status("job-1")["runs"][0]["run_id"], "run-1")
        self.assertEqual(api.logs("run-1", 3, 20)["records"][0]["id"], 1)
        self.assertEqual(api.agent_events("run-1")[0]["event"], "model_response")
        self.assertEqual(api.evidence("run-1")["schema"], "tempera.run-evidence.v1")
        self.assertEqual(api.environment_status()["gateway"]["status"], "ok")


if __name__ == "__main__":
    unittest.main()
