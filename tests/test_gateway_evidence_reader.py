import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from tempera.verification import EvidenceProvenance
from tempera.verification.reader import GatewayEvidenceReader


class _Evidence:
    def read(self, digest):
        return b"filtered evidence"

    def read_traffic_captures(self, *, task_id, intent_id, digest):
        return ({
            "capture_id": 1,
            "task_id": task_id,
            "intent_id": intent_id,
            "action_id": "action-1",
            "request_digest": "b" * 64,
            "status_code": 200,
            "response_sha256": digest,
            "captured_at": "2026-12-01T00:00:00Z",
        },)


class GatewayEvidenceReaderTests(unittest.TestCase):
    def test_independent_gateway_requires_manifest_access_and_correlation(self):
        digest = "a" * 64
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            events = root / "events.jsonl"
            event = {
                "event_id": "gateway-1",
                "run_id": "run-1",
                "action_id": "action-1",
                "method": "GET",
                "url": "http://target.test/admin",
                "status_code": 200,
                "source": "remote-gateway",
                "independent": True,
                "observed_by": "gateway-01",
                "response_sha256": digest,
            }
            events.write_text(json.dumps(event) + "\n", encoding="utf-8")
            manifest = {
                "run_id": "run-1",
                "source": "remote-gateway",
                "independent": True,
                "access": {"read": True},
                "files": [{
                    "path": "events.jsonl",
                    "sha256": hashlib.sha256(events.read_bytes()).hexdigest(),
                    "bytes": events.stat().st_size,
                }],
            }
            (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            captures = GatewayEvidenceReader(_Evidence(), events, run_id="run-1").read_captures(
                task_id=7, intent_id=3, digest=digest,
            )
        self.assertEqual(captures[0].provenance, EvidenceProvenance.INDEPENDENT_CONFIRMED)
        self.assertEqual(captures[0].gateway_event_id, "gateway-1")
        self.assertEqual(captures[0].endpoint_key, "http://target.test/admin")

    def test_independent_boolean_without_access_is_not_trusted(self):
        digest = "a" * 64
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            events = root / "events.jsonl"
            events.write_text(json.dumps({
                "event_id": "gateway-1", "run_id": "run-1", "action_id": "action-1",
                "url": "http://target.test/", "source": "remote-gateway",
                "independent": True, "observed_by": "gateway-01",
            }) + "\n", encoding="utf-8")
            (root / "manifest.json").write_text(json.dumps({
                "run_id": "run-1", "source": "remote-gateway", "independent": True,
                "files": [{"path": "events.jsonl", "sha256": hashlib.sha256(events.read_bytes()).hexdigest(),
                           "bytes": events.stat().st_size}],
            }), encoding="utf-8")
            captures = GatewayEvidenceReader(_Evidence(), events, run_id="run-1").read_captures(
                task_id=7, intent_id=3, digest=digest,
            )
        self.assertEqual(captures[0].provenance, EvidenceProvenance.UNAVAILABLE)


if __name__ == "__main__":
    unittest.main()
