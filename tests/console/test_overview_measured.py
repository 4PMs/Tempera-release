import hashlib
import json
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from tests.console import test_product
def export(root: Path, run_id: str, *, tokens=None) -> None:
    folder = root / "agent-runs" / run_id
    folder.mkdir(parents=True)
    result = {"task_id": 1, "status": "done", "actions": [], "findings": [], "run_dir": run_id}
    run = {"task_id": 1}
    if tokens is not None:
        run["usage"] = {"total_tokens": tokens, "model": "m1", "provider": "deepseek"}
        run["timing"] = {"started_at": "2026-12-01T00:00:00+00:00", "duration_sec": 1.0}
    data = json.dumps(result).encode()
    (folder / "report.json").write_bytes(data)
    run["artifacts"] = [{"name": "report.json", "sha256": hashlib.sha256(data).hexdigest()}]
    (folder / "run.json").write_text(json.dumps(run))


class OverviewMeasured(TestCase):
    setUpClass = classmethod(test_product.Product.setUpClass.__func__)

    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        patcher = patch.object(self.app, "INPUT", Path(self._temp.name))
        patcher.start()
        self.addCleanup(patcher.stop)
        for run in self.client.get("/api/runs").json():
            self.client.delete("/api/runs/" + run["run_id"])

    def add(self, run_id, **kwargs):
        export(Path(self._temp.name), run_id, **kwargs)
        self.client.post("/api/product/imports/" + run_id).raise_for_status()

    def usage(self):
        return self.client.get("/api/overview").json()["token_usage"]

    def test_no_run_reported_tokens_means_unknown_not_zero(self):
        self.add("overview-unmeasured")
        usage = self.usage()
        self.assertIsNone(usage["total_tokens"])
        self.assertEqual(usage["measured_runs"], 0)

    def test_only_measured_runs_are_summed(self):
        self.add("overview-a", tokens=1500)
        self.add("overview-b", tokens=500)
        self.add("overview-c")
        usage = self.usage()
        self.assertEqual((usage["total_tokens"], usage["measured_runs"]), (2000, 2))
