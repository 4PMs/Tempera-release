import hashlib
import json
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from tests.console import test_product
class NativeAgentEvents(TestCase):
    setUpClass = classmethod(test_product.Product.setUpClass.__func__)

    def test_finished_agent_export_exposes_its_actions_as_events(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(self.app, "INPUT", Path(temp)):
            run_id = "native-events-fixture"
            source = Path(temp) / "agent-runs" / run_id
            source.mkdir(parents=True)
            data = json.dumps({"task_id": 1, "status": "done", "actions": [
                {"action_key": "a1", "intent_id": 3, "owner": "worker-1#1",
                 "status": "filtered", "status_code": 200},
            ]}).encode()
            (source / "report.json").write_bytes(data)
            (source / "run.json").write_text(json.dumps({"task_id": 1, "artifacts": [
                {"name": "report.json", "sha256": hashlib.sha256(data).hexdigest()}]}))
            self.client.post("/api/product/imports/" + run_id).raise_for_status()

            events = self.client.get(f"/api/runs/{run_id}/agent-events").json()

            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["event"], "action_attempt")
            self.assertEqual(events[0]["action_id"], "a1")
            self.assertEqual(events[0]["status_code"], 200)

    def test_run_without_any_agent_data_still_returns_empty_events(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(self.app, "INPUT", Path(temp)):
            run_id = "native-events-empty"
            agent = Path(temp) / "agent" / run_id
            agent.mkdir(parents=True)
            (agent / "result.json").write_text('{"status":"completed"}')
            self.client.post("/api/product/imports/" + run_id).raise_for_status()
            self.assertEqual(self.client.get(f"/api/runs/{run_id}/agent-events").json(), [])
