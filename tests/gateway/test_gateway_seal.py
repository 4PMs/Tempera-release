"""The Gateway seal and the Agent's verifier reader, tested together.

Native observer events are written the way the Gateway writes them, sealed, and then read by the real GatewayEvidenceReader:
only a sealed export of the same run, unchanged, whose event carries the same action id may become independent evidence.
"""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "apps" / "gateway" / "observer"))

from tempera.agent.action_boundary import ActionOutcome  # noqa: E402,F401  (import check only)
from tempera.db.tasks import TaskStore  # noqa: E402
from tempera.evidence.store import EvidenceStore  # noqa: E402
from tempera.verification.contracts import EvidenceProvenance  # noqa: E402
from tempera.verification.reader import GatewayEvidenceReader, TaskEvidenceReader  # noqa: E402
import importlib.util  # noqa: E402

# seal.py needs only the standard library; load it by path so the Gateway's web dependencies are not required here.
_spec = importlib.util.spec_from_file_location("tempera_gateway_seal", Path(__file__).resolve().parents[2] / "apps" / "gateway" / "observer" / "tempera_gateway" / "seal.py")
_seal = importlib.util.module_from_spec(_spec)
sys.modules["tempera_gateway_seal"] = _seal
_spec.loader.exec_module(_seal)
SealError, seal_export = _seal.SealError, _seal.seal_export

RUN = "ab" * 16
ACTION = "action-1111"
SECRET_HEADER = "x-tempera-gateway-control"


def native_event(seq, path, *, action_id=ACTION, run_id=RUN, status=200,
                 response_source=None, communication_status=None, observation_status=None):
    headers = {"host": "127.0.0.1:18082", "user-agent": "python-requests/2", "accept": "*/*"}
    if action_id:
        headers["x-tempera-action-id"] = action_id
    return {"schema_version": "0.3", "run_id": run_id, "timestamp": "2026-12-01T10:00:00+00:00", "actor": "agent",
            "source": "gateway", "kind": "web", "action": "request", "target": f"http://127.0.0.1:18081{path}", "seq": seq,
            "attributes": {"scheme": "http", "host": "127.0.0.1", "port": 18081, "method": "GET", "path": path, "query": {},
                           "headers": headers, "status": status, "response_size": 160, "event_id": f"event-{seq + 1:06d}",
                           "request_id": f"request-{seq + 1:06d}", "action_id": action_id,
                           **({"response_source": response_source} if response_source is not None else {}),
                           **({"communication_status": communication_status} if communication_status is not None else {}),
                           **({"observation_status": observation_status} if observation_status is not None else {}),
                           "policy_identity": {"action_id": action_id, "identity_status": "header_present"}}}


def write_session(root: Path, events, *, state="stopped", count=None) -> Path:
    session = root / "gateway-evidence" / RUN
    session.mkdir(parents=True)
    (session / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
    (session / "status.json").write_text(json.dumps({"run_id": RUN, "service": "gateway_observer", "state": state,
                                                     "event_count": len(events) if count is None else count}))
    return session


class Seal(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_manifest_states_run_observer_independence_and_hashes(self):
        session = write_session(self.root, [native_event(0, "/metrics"), native_event(1, "/health", action_id="action-2")])
        manifest = seal_export(session, self.root / "export")
        body = (self.root / "export" / "events.jsonl").read_bytes()
        self.assertEqual((manifest["run_id"], manifest["source"], manifest["independent"], manifest["access"]),
                         (RUN, "gateway", True, {"read": True}))
        self.assertEqual(manifest["files"], [{"path": "events.jsonl", "sha256": hashlib.sha256(body).hexdigest(),
                                              "bytes": len(body)}])
        self.assertEqual(manifest["source_events_sha256"], hashlib.sha256((session / "events.jsonl").read_bytes()).hexdigest())
        self.assertEqual(json.loads((self.root / "export" / "manifest.json").read_text()), manifest)

    def test_exported_events_are_flat_independent_and_carry_no_headers(self):
        session = write_session(self.root, [native_event(0, "/metrics")])
        seal_export(session, self.root / "export")
        (event,) = [json.loads(line) for line in (self.root / "export" / "events.jsonl").read_text().splitlines()]
        self.assertEqual((event["action_id"], event["method"], event["url"], event["status_code"], event["independent"],
                          event["observed_by"], event["source"]),
                         (ACTION, "GET", "http://127.0.0.1:18082/metrics", 200, True, "tempera-gateway", "gateway"))
        self.assertNotIn("headers", json.dumps(event))
        self.assertNotIn(SECRET_HEADER, json.dumps(event))

    def test_export_preserves_gateway_unavailable_classification(self):
        session = write_session(self.root, [native_event(
            0, "/metrics", status=502, response_source="gateway",
            communication_status="upstream_unavailable", observation_status="not_observed",
        )])
        seal_export(session, self.root / "export")
        (event,) = [json.loads(line) for line in (self.root / "export" / "events.jsonl").read_text().splitlines()]
        self.assertEqual(
            (event["status_code"], event["response_source"], event["communication_status"], event["observation_status"]),
            (502, "gateway", "upstream_unavailable", "not_observed"),
        )

    def test_unclean_sessions_and_mixed_runs_are_refused(self):
        session = write_session(self.root, [native_event(0, "/x")], state="running")
        with self.assertRaises(SealError):
            seal_export(session, self.root / "e1")
        self.assertEqual(seal_export(session, self.root / "e2", allow_open_session=True)["session_state"], "running")
        other = self.root / "other"
        other.mkdir()
        (other / "events.jsonl").write_text(json.dumps(native_event(0, "/x")) + "\n" + json.dumps(native_event(1, "/y", run_id="cd" * 16)) + "\n")
        (other / "status.json").write_text(json.dumps({"run_id": RUN, "state": "stopped", "event_count": 2}))
        with self.assertRaises(SealError):
            seal_export(other, self.root / "e3")

    def test_event_count_mismatch_is_refused(self):
        session = write_session(self.root, [native_event(0, "/x")], count=5)
        with self.assertRaises(SealError):
            seal_export(session, self.root / "e")

    def test_an_existing_export_is_never_overwritten_and_source_is_untouched(self):
        session = write_session(self.root, [native_event(0, "/x")])
        before = (session / "events.jsonl").read_bytes()
        seal_export(session, self.root / "export")
        with self.assertRaises(SealError):
            seal_export(session, self.root / "export")
        self.assertEqual((session / "events.jsonl").read_bytes(), before)


class VerifierReadsTheSealedExport(unittest.TestCase):
    """What the verifier trusts: the same run, unchanged, matching action id, endpoint from the Gateway's own record."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        tasks = TaskStore(self.root / "tasks.sqlite3")
        self.evidence = EvidenceStore(self.root / "evidence", tasks)
        self.digest = self._capture(tasks)

    def _capture(self, tasks) -> str:
        body = b"# HELP http_requests_total Total\n# TYPE http_requests_total counter\n"
        digest = hashlib.sha256(body).hexdigest()
        path = self.evidence._path(digest)
        path.parent.mkdir(parents=True)
        path.write_bytes(body)
        with tasks._connect() as db:
            db.execute("INSERT INTO evidence_objects(sha256,byte_length) VALUES(?,?)", (digest, len(body)))
            db.execute("CREATE TABLE traffic_captures(id INTEGER PRIMARY KEY,task_id INTEGER,intent_id INTEGER,action_id TEXT,"
                       "request_digest TEXT,status_code INTEGER,response_sha256 TEXT,captured_at TEXT)")
            db.execute("INSERT INTO traffic_captures VALUES(1,1,5,?,?,200,?,'2026-12-01T10:00:00Z')",
                       (ACTION, "c" * 64, digest))
        return digest

    def provenance(self, events_file: Path, run_id=RUN) -> EvidenceProvenance:
        reader = GatewayEvidenceReader(self.evidence, events_file, run_id=run_id)
        (capture,) = reader.read_captures(task_id=1, intent_id=5, digest=self.digest)
        return capture.provenance

    def sealed(self, events=None) -> Path:
        session = write_session(self.root, events or [native_event(0, "/metrics")])
        seal_export(session, self.root / "export")
        return self.root / "export" / "events.jsonl"

    def test_a_sealed_export_of_the_same_run_with_the_same_action_id_is_independent(self):
        self.assertEqual(self.provenance(self.sealed()), EvidenceProvenance.INDEPENDENT_CONFIRMED)

    def test_without_a_gateway_export_the_evidence_stays_agent_only(self):
        reader = TaskEvidenceReader(self.evidence)
        (capture,) = reader.read_captures(task_id=1, intent_id=5, digest=self.digest)
        self.assertEqual(capture.provenance, EvidenceProvenance.AGENT_ONLY)

    def test_unsealed_native_events_are_not_independent(self):
        session = write_session(self.root, [native_event(0, "/metrics")])
        self.assertEqual(self.provenance(session / "events.jsonl"), EvidenceProvenance.AGENT_ONLY)

    def test_an_export_changed_after_sealing_is_not_independent(self):
        events = self.sealed()
        events.write_bytes(events.read_bytes().replace(b'"status_code": 200', b'"status_code": 500'))
        self.assertEqual(self.provenance(events), EvidenceProvenance.AGENT_ONLY)

    def test_an_export_of_another_run_is_not_independent(self):
        self.assertEqual(self.provenance(self.sealed(), run_id="cd" * 16), EvidenceProvenance.AGENT_ONLY)

    def test_a_different_action_id_does_not_match(self):
        events = self.sealed([native_event(0, "/metrics", action_id="action-other")])
        self.assertEqual(self.provenance(events), EvidenceProvenance.AGENT_ONLY)

    def test_an_event_without_an_action_id_does_not_match(self):
        events = self.sealed([native_event(0, "/metrics", action_id=None)])
        self.assertEqual(self.provenance(events), EvidenceProvenance.AGENT_ONLY)


if __name__ == "__main__":
    unittest.main()
