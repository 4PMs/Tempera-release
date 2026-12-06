import hashlib
import json
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from tempera.db.tasks import TaskStore
from tests.console import test_product
def native_export(root: Path, run_id: str, *, with_finding: bool) -> None:
    folder = root / "agent-runs" / run_id
    folder.mkdir(parents=True)
    report = json.dumps({"task_id": 1, "status": "done", "actions": [], "findings": [], "run_dir": run_id}).encode()
    (folder / "report.json").write_bytes(report)
    (folder / "run.json").write_text(json.dumps({"task_id": 1, "artifacts": [
        {"name": "report.json", "sha256": hashlib.sha256(report).hexdigest()}]}))
    database = folder / "tasks.sqlite3"
    TaskStore(database)
    if not with_finding:
        return
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("INSERT INTO tasks(id,exploration_id,description,goal) VALUES(1,1,'d','g')")
        db.execute("INSERT INTO nodes(id,exploration_id,kind,state,text,origin) "
                   "VALUES(6,1,'finding','confirmed','f','planner')")
        db.execute("INSERT INTO finding_records(id,task_id,node_id,name,severity,status,summary,cwe_id) "
                   "VALUES(1,1,6,'Exposed metrics','medium','confirmed','metrics readable','CWE-200')")


class NativeAgentFindings(TestCase):
    setUpClass = classmethod(test_product.Product.setUpClass.__func__)

    def weaknesses(self, run_id: str, *, with_finding: bool) -> dict:
        with tempfile.TemporaryDirectory() as temp, patch.object(self.app, "INPUT", Path(temp)):
            native_export(Path(temp), run_id, with_finding=with_finding)
            self.client.post("/api/product/imports/" + run_id).raise_for_status()
            return self.client.get(f"/api/runs/{run_id}/weaknesses").json()

    def test_finding_in_finished_agent_export_reaches_weaknesses(self):
        result = self.weaknesses("native-findings-fixture", with_finding=True)
        (weakness,) = [w for w in result["weaknesses"] if w["id"] == "CWE-200"]
        self.assertEqual(weakness["name"], "Exposed metrics")
        self.assertEqual(weakness["finding_status"], "confirmed")
        self.assertEqual(weakness["summary"], "metrics readable")

    def test_export_without_findings_has_no_weaknesses(self):
        result = self.weaknesses("native-findings-none", with_finding=False)
        self.assertEqual(result["weaknesses"], [])
