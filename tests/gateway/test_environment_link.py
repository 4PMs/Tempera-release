import hashlib
import json
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from console.backend.runs import environment_link
from tempera.agent.run_identity import environment_id, run_identity
from tempera.db.tasks import TaskStore
from tests.console import test_product
TARGET = "http://10.0.0.5:8080/"


def environment(name, base_url, *, allowed=(), excluded=(), ports=""):
    return {"name": name, "base_url": base_url, "excluded_hosts": list(excluded),
            "scope": {"allowed": list(allowed), "ports": ports}}


class Candidates(TestCase):
    def test_single_match_is_only_a_suggestion(self):
        result = environment_link.candidates([TARGET + "metrics"], [environment("lab", "http://10.0.0.5:8080")])
        self.assertEqual(result["state"], "single")
        self.assertEqual([c["environment_id"] for c in result["candidates"]], ["lab"])
        self.assertFalse(result["auto_linked"])

    def test_multiple_matches_are_not_resolved(self):
        envs = [environment("a", "http://10.0.0.5:8080"), environment("b", "http://10.0.0.5:9090")]
        self.assertEqual(environment_link.candidates([TARGET], envs)["state"], "multiple")

    def test_endpoint_outside_the_agreed_scope_is_rejected(self):
        urls = [TARGET, "http://10.9.9.9/admin"]
        envs = [environment("lab", "http://10.0.0.5:8080", allowed=["10.0.0.0/24"])]
        result = environment_link.candidates(urls, envs)
        self.assertEqual(result["state"], "none")
        self.assertEqual(result["rejected"], [{"environment_id": "lab", "reason": "host_outside"}])

    def test_excluded_host_and_port_scope_reject(self):
        excluded = environment("x", "http://10.0.0.5:8080", excluded=["10.0.0.5"])
        ports = environment("p", "http://10.0.0.5:8080", ports="443")
        self.assertEqual(environment_link.candidates([TARGET], [excluded])["rejected"][0]["reason"], "host_excluded")
        self.assertEqual(environment_link.candidates([TARGET], [ports])["rejected"][0]["reason"], "port_outside_scope")

    def test_other_base_url_or_no_environment_gives_none(self):
        self.assertEqual(environment_link.candidates([TARGET], [environment("o", "http://192.168.1.1")])["state"], "none")
        self.assertEqual(environment_link.candidates([TARGET], [])["state"], "none")
        self.assertEqual(environment_link.candidates([], [environment("lab", "http://10.0.0.5:8080")])["state"], "none")


class AgentRunIdentity(TestCase):
    def test_environment_id_is_taken_only_from_a_clean_string(self):
        self.assertEqual(run_identity({"environment_id": " lab "}), {"environment_id": "lab"})
        for bad in (None, "", "   ", 7, "x" * 129, "a\nb"):
            with self.subTest(bad):
                self.assertIsNone(environment_id({"environment_id": bad}))
        self.assertEqual(run_identity({}), {})


def native_export(root: Path, run_id: str, *, hint=None, findings=True, endpoints=(TARGET,)) -> Path:
    folder = root / "agent-runs" / run_id
    folder.mkdir(parents=True)
    report = json.dumps({"task_id": 1, "status": "done", "actions": [], "findings": [], "marker": run_id}).encode()
    (folder / "report.json").write_bytes(report)
    run = {"task_id": 1, "artifacts": [{"name": "report.json", "sha256": hashlib.sha256(report).hexdigest()}]}
    if hint:
        run["environment_id"] = hint
    (folder / "run.json").write_text(json.dumps(run))
    database = folder / "tasks.sqlite3"
    TaskStore(database)
    with closing(sqlite3.connect(database)) as db, db:
        for url in endpoints:
            db.execute("INSERT INTO assets(kind,asset_key) VALUES('endpoint',?)", (url,))
        if findings:
            db.execute("INSERT INTO tasks(id,exploration_id,description,goal) VALUES(1,1,'d','g')")
            db.execute("INSERT INTO nodes(id,exploration_id,kind,state,text,origin) "
                       "VALUES(6,1,'finding','confirmed','f','planner')")
            db.execute("INSERT INTO finding_records(id,task_id,node_id,name,severity,status,summary,cwe_id) "
                       "VALUES(1,1,6,'Exposed metrics','medium','confirmed','metrics readable','CWE-200')")
    return folder


class EnvironmentLinkApi(TestCase):
    setUpClass = classmethod(test_product.Product.setUpClass.__func__)

    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        patcher = patch.object(self.app, "INPUT", Path(self._temp.name))
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in ("lab-env", "other-env"):
            self.app.store.delete_environment(name)
        self.app.store.add_environment("lab-env", "http://10.0.0.5:8080")

    def import_run(self, run_id, body=None, **export):
        native_export(Path(self._temp.name), run_id, **export)
        return self.client.post("/api/product/imports/" + run_id, json=body) if body is not None \
            else self.client.post("/api/product/imports/" + run_id)

    def test_import_without_an_environment_stays_unlinked_and_lists_candidates(self):
        response = self.import_run("link-none")
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertIsNone(data["environment"])
        self.assertEqual(data["environment_candidates"]["state"], "single")
        self.assertIsNone(self.client.get("/api/runs/link-none/summary").json()["environment"])

    def test_registered_environment_id_in_run_json_links_the_run(self):
        data = self.import_run("link-hint", hint="lab-env").json()
        self.assertEqual(data["environment"], {"environment_id": "lab-env", "source": "agent_run_json"})
        self.assertEqual(self.client.get("/api/runs/link-hint/summary").json()["environment"], "lab-env")

    def test_unregistered_hint_is_not_linked(self):
        data = self.import_run("link-unknown", hint="not-registered").json()
        self.assertIsNone(data["environment"])

    def test_explicit_choice_must_be_a_registered_environment(self):
        response = self.import_run("link-bad", body={"environment_id": "nope"})
        self.assertEqual(response.status_code, 422)
        self.assertNotIn("link-bad", self.client.get("/api/runs").text)

    def test_link_later_and_conflicting_link_is_refused(self):
        self.import_run("link-later")
        self.app.store.add_environment("other-env", "http://10.0.0.5:8080")
        ok = self.client.put("/api/runs/link-later/environment-link", json={"environment_id": "lab-env"})
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json()["linked"]["environment_id"], "lab-env")
        again = self.client.put("/api/runs/link-later/environment-link", json={"environment_id": "lab-env"})
        self.assertEqual(again.status_code, 200)
        clash = self.client.put("/api/runs/link-later/environment-link", json={"environment_id": "other-env"})
        self.assertEqual(clash.status_code, 409)
        self.assertEqual(self.client.put("/api/runs/link-later/environment-link", json={}).status_code, 422)

    def test_same_agent_report_is_not_imported_twice(self):
        first = native_export(Path(self._temp.name), "dup-a")
        copy = Path(self._temp.name) / "agent-runs" / "dup-b"
        copy.mkdir(parents=True)
        for item in first.iterdir():
            (copy / item.name).write_bytes(item.read_bytes())
        self.assertEqual(self.client.post("/api/product/imports/dup-a").status_code, 201)
        second = self.client.post("/api/product/imports/dup-b")
        self.assertEqual(second.status_code, 409)
        self.assertIn("dup-a", second.json()["detail"])

    def test_environment_findings_keep_pending_runs_unproven_and_never_mark_fixed(self):
        self.import_run("link-findings", hint="lab-env")
        self.import_run("link-findings-2", hint="lab-env", findings=False)
        listing = self.client.get("/api/environments/lab-env/findings").json()
        runs = {run["run_id"] for item in listing["findings"] for run in item.get("runs", [])}
        self.assertNotIn("link-findings", runs)  # a candidate nobody accepted proves nothing
        for item in listing["findings"]:
            self.assertNotEqual(item["status"], "fixed")
        raw = self.client.get("/api/runs/link-findings/weaknesses").json()
        self.assertEqual([w["id"] for w in raw["weaknesses"]], ["CWE-200"])  # the per-run record is kept
