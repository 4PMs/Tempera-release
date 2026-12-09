"""The same Run, verified again against the Gateway's sealed export. Valid, wrong and thin cases; nothing is promoted by default."""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "apps" / "gateway" / "observer"))

from tempera.db.tasks import TaskStore  # noqa: E402
from tempera.verification.post_run import PostRunError, RESULT_FILE, SOURCE_FILE, verify_run_with_gateway  # noqa: E402
import importlib.util  # noqa: E402

# seal.py needs only the standard library; load it by path so the Gateway's web dependencies are not required here.
_spec = importlib.util.spec_from_file_location("tempera_gateway_seal", Path(__file__).resolve().parents[2] / "apps" / "gateway" / "observer" / "tempera_gateway" / "seal.py")
_seal = importlib.util.module_from_spec(_spec)
sys.modules["tempera_gateway_seal"] = _seal
_spec.loader.exec_module(_seal)
seal_export = _seal.seal_export
from tests.gateway.test_gateway_seal import ACTION, native_event  # noqa: E402

METRICS = b"# HELP http_requests_total Total\n# TYPE http_requests_total counter\nhttp_requests_total 12\n"
HEALTH = b'{"status":"ok"}'
ENDPOINT = "http://127.0.0.1:18082/metrics"


class PostRun(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.run_id = "ab" * 16
        self.run_dir = self.root / "runs" / self.run_id
        self.run_dir.mkdir(parents=True)

    def make_run(self, body=METRICS, *, claim=None, status=200):
        """Build the Agent side of a finished Run: task database, evidence blob, capture, and the in-run shadow file."""
        tasks = TaskStore(self.run_dir / "tasks.sqlite3")
        digest = hashlib.sha256(body).hexdigest()
        blob = self.run_dir / "evidence" / "blobs" / digest[:2] / f"{digest}.bin"
        blob.parent.mkdir(parents=True)
        blob.write_bytes(body)
        task_id = tasks.create("d", "g")
        with tasks._connect() as db:
            exploration = db.execute("SELECT exploration_id FROM tasks WHERE id=?", (task_id,)).fetchone()[0]
            intent_id = db.execute("INSERT INTO nodes(exploration_id,kind,state,text,origin) VALUES(?,'intent','done',?,'planner')",
                                   (exploration, json.dumps({"kind": "http_get", "url": "http://127.0.0.1:18082/metrics"}))).lastrowid
            db.execute("INSERT INTO evidence_objects VALUES(?,?)", (digest, len(body)))
            db.execute("CREATE TABLE traffic_captures(id INTEGER PRIMARY KEY,task_id INTEGER,intent_id INTEGER,action_id TEXT,"
                       "request_digest TEXT,status_code INTEGER,response_sha256 TEXT,captured_at TEXT)")
            db.execute("INSERT INTO traffic_captures VALUES(1,?,?,?,?,?,?,'2026-12-01T10:00:00Z')",
                       (task_id, intent_id, ACTION, "c" * 64, status, digest))
        shadow = {"mode": "shadow", "metrics": {"total": 1}, "results": [{
            "legacy_status": "confirmed",
            "finding": {"source_intent_id": intent_id, "task_id": task_id, "name": "Metrics exposed", "severity": "medium", "summary": "s",
                        "endpoint_key": ENDPOINT, "evidence_refs": [digest], "fact_ids": [9],
                        "claim": claim if claim is not None else {"claim_type": "exposure_signature", "evidence_refs": [],
                                                                  "parameters": {"signature": "prometheus_metrics"}}},
            "verdict": {"verdict": "inconclusive"}, "error": None}]}
        (self.run_dir / SOURCE_FILE).write_text(json.dumps(shadow), encoding="utf-8")
        return digest

    def seal(self, *, run_id=None, action_id=ACTION, path="/metrics", status=200):
        run_id = run_id or self.run_id
        session = self.root / "gw" / run_id
        session.mkdir(parents=True)
        events = [native_event(0, path, action_id=action_id, run_id=run_id, status=status)]
        (session / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
        (session / "status.json").write_text(json.dumps({"run_id": run_id, "state": "stopped", "event_count": 1}))
        seal_export(session, self.root / "export")
        return self.root / "export"

    def result(self, export):
        before = (self.run_dir / SOURCE_FILE).read_bytes()
        document = verify_run_with_gateway(self.run_dir, export)
        self.assertEqual((self.run_dir / SOURCE_FILE).read_bytes(), before)  # the in-run record is never rewritten
        self.assertEqual(json.loads((self.run_dir / RESULT_FILE).read_text(encoding="utf-8")), document)
        return document, document["results"][0]["verdict"]

    def test_a_valid_claim_with_the_sealed_export_of_this_run_is_verified(self):
        self.make_run()
        document, verdict = self.result(self.seal())
        self.assertEqual((verdict["verdict"], verdict["evidence_provenance"], verdict["evidence_correlation"]),
                         ("verified", "independent_confirmed", "matched"))
        self.assertTrue(document["gateway"]["manifest_verified"])
        self.assertEqual((document["correlation"]["status"], document["correlation"]["matched_count"]), ("completed", 1))
        self.assertEqual(document["stage"], "post_run_gateway")

    def test_a_wrong_claim_is_refuted_even_with_independent_evidence(self):
        self.make_run(HEALTH)
        _document, verdict = self.result(self.seal())
        self.assertEqual(verdict["verdict"], "refuted")

    def test_a_finding_with_no_claim_stays_inconclusive_despite_independent_evidence(self):
        self.make_run(claim={})
        _document, verdict = self.result(self.seal())
        self.assertEqual(verdict["verdict"], "inconclusive")
        self.assertIn("finding has no ClaimSpec", verdict["reasons"])

    def test_without_a_gateway_export_nothing_is_independent(self):
        self.make_run()
        document, verdict = self.result(self.root / "no-such-export")
        self.assertEqual((verdict["verdict"], verdict["evidence_provenance"]), ("inconclusive", "agent_only"))
        self.assertFalse(document["gateway"]["manifest_verified"])
        self.assertNotEqual(document["correlation"]["status"], "completed")

    def test_an_export_of_another_run_is_not_trusted(self):
        self.make_run()
        document, verdict = self.result(self.seal(run_id="cd" * 16))
        self.assertEqual((verdict["verdict"], verdict["evidence_provenance"]), ("inconclusive", "agent_only"))
        self.assertFalse(document["gateway"]["manifest_verified"])

    def test_an_export_changed_after_sealing_is_not_trusted(self):
        self.make_run()
        export = self.seal()
        events = export / "events.jsonl"
        events.write_bytes(events.read_bytes().replace(b'"status_code": 200', b'"status_code": 200 '))
        document, verdict = self.result(export)
        self.assertEqual(verdict["evidence_provenance"], "agent_only")
        self.assertFalse(document["gateway"]["manifest_verified"])

    def test_a_different_action_id_is_not_a_correlation(self):
        self.make_run()
        _document, verdict = self.result(self.seal(action_id="action-someone-else"))
        self.assertEqual((verdict["verdict"], verdict["evidence_provenance"]), ("inconclusive", "agent_only"))

    def test_a_run_that_was_not_verified_in_shadow_mode_is_refused(self):
        with self.assertRaises(PostRunError):
            verify_run_with_gateway(self.run_dir, self.root / "export")

    def test_running_it_twice_gives_the_same_verdict(self):
        self.make_run()
        export = self.seal()
        first = verify_run_with_gateway(self.run_dir, export)["results"][0]["verdict"]
        second = verify_run_with_gateway(self.run_dir, export)["results"][0]["verdict"]
        self.assertEqual(first, second)

    def set_endpoint(self, endpoint):
        path = self.run_dir / SOURCE_FILE
        shadow = json.loads(path.read_text(encoding="utf-8"))
        shadow["results"][0]["finding"]["endpoint_key"] = endpoint
        path.write_text(json.dumps(shadow), encoding="utf-8")

    def test_a_finding_about_the_target_is_correlated_to_the_gateway_record_of_the_target(self):
        # The Gateway answers on 127.0.0.1:18082 and forwards to :18081 (upstream_url); the finding names the target.
        self.make_run()
        self.set_endpoint("http://127.0.0.1:18081/metrics")
        document, verdict = self.result(self.seal())
        self.assertEqual((verdict["verdict"], verdict["evidence_correlation"]), ("verified", "matched"))
        self.assertEqual(document["metrics"]["verified"], 1)

    def test_a_finding_about_some_other_endpoint_is_contradicted_not_verified(self):
        self.make_run()
        self.set_endpoint("http://127.0.0.1:18081/admin/export.csv")
        document, verdict = self.result(self.seal())
        self.assertEqual((verdict["verdict"], verdict["evidence_correlation"]), ("inconclusive", "mismatch"))
        self.assertIn("contradicted: evidence endpoint does not match the Finding endpoint", verdict["reasons"])
        self.assertEqual(document["results"][0]["basis"], "contradicted")
        self.assertEqual((document["metrics"]["contradicted"], document["metrics"]["insufficient"]), (1, 0))

    def test_a_gateway_that_saw_another_status_contradicts_the_agent_and_nothing_is_verified(self):
        self.make_run(status=200)
        document, verdict = self.result(self.seal(status=404))
        self.assertEqual((verdict["verdict"], verdict["evidence_provenance"]), ("inconclusive", "mismatch"))
        self.assertEqual(document["results"][0]["basis"], "contradicted")

    def test_no_action_id_on_either_side_is_not_a_correlation(self):
        self.make_run()
        with TaskStore(self.run_dir / "tasks.sqlite3")._connect() as db:
            db.execute("UPDATE traffic_captures SET action_id=NULL")
        document, verdict = self.result(self.seal(action_id=None))
        self.assertEqual((verdict["verdict"], verdict["evidence_provenance"]), ("inconclusive", "agent_only"))
        self.assertEqual(document["results"][0]["basis"], "insufficient")

    def test_the_run_id_the_gateway_sealed_may_differ_from_the_agents_folder_name(self):
        self.make_run()
        console_id = "ef" * 16
        export = self.seal(run_id=console_id)
        refused = verify_run_with_gateway(self.run_dir, export)
        self.assertFalse(refused["gateway"]["manifest_verified"])
        accepted = verify_run_with_gateway(self.run_dir, export, run_id=console_id)
        self.assertTrue(accepted["gateway"]["manifest_verified"])
        self.assertEqual((accepted["run_id"], accepted["agent_run_id"]), (console_id, self.run_id))
        self.assertEqual(accepted["metrics"]["verified"], 1)

    def test_an_unsupported_claim_is_insufficient_not_refuted(self):
        self.make_run(claim={})
        document, _verdict = self.result(self.seal())
        self.assertEqual(document["results"][0]["basis"], "insufficient")
        self.assertEqual((document["metrics"]["refuted"], document["metrics"]["insufficient"]), (0, 1))


if __name__ == "__main__":
    unittest.main()
