import hashlib
import json
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from tests.console import test_product
def export(root: Path, run_id: str, status: str) -> None:
    folder = root / "agent-runs" / run_id
    folder.mkdir(parents=True)
    report = json.dumps({"task_id": 1, "status": status, "actions": [{"action_key": "a1", "status": "filtered",
                                                                         "status_code": 200}],
                         "findings": [], "run_dir": run_id}).encode()
    (folder / "report.json").write_bytes(report)
    (folder / "run.json").write_text(json.dumps({"task_id": 1, "artifacts": [
        {"name": "report.json", "sha256": hashlib.sha256(report).hexdigest()}]}))


class NativeAgentStatus(TestCase):
    setUpClass = classmethod(test_product.Product.setUpClass.__func__)

    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        patcher = patch.object(self.app, "INPUT", Path(self._temp.name))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_run_that_stopped_at_its_step_limit_is_listed_with_its_reason(self):
        export(Path(self._temp.name), "status-step-limit", "step_limit")
        self.assertIn("status-step-limit", self.client.get("/api/product/imports").json())
        self.client.post("/api/product/imports/status-step-limit").raise_for_status()
        summary = self.client.get("/api/runs/status-step-limit/summary").json()
        self.assertEqual((summary["status"], summary["termination_reason"]), ("completed", "step_limit"))

    def test_done_has_no_termination_reason_and_timeout_is_a_failure(self):
        for status, expected in (("done", ("completed", None)), ("timeout", ("failed", "timeout"))):
            with self.subTest(status):
                run_id = f"status-{status}"
                export(Path(self._temp.name), run_id, status)
                self.client.post("/api/product/imports/" + run_id).raise_for_status()
                summary = self.client.get(f"/api/runs/{run_id}/summary").json()
                self.assertEqual((summary["status"], summary["termination_reason"]), expected)

    def test_a_run_that_ended_idle_is_listed_with_its_reason_and_is_not_a_reached_goal(self):
        export(Path(self._temp.name), "status-waiting", "waiting")
        self.assertIn("status-waiting", self.client.get("/api/product/imports").json())
        self.client.post("/api/product/imports/status-waiting").raise_for_status()
        summary = self.client.get("/api/runs/status-waiting/summary").json()
        self.assertEqual((summary["status"], summary["termination_reason"], summary["goal_success"]),
                         ("completed", "waiting", None))
