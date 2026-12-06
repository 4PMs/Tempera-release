import json
import tempfile
import unittest
from pathlib import Path

from console.backend.runs.local_gateway import seal_gateway_export
from console.backend.runs.agent_findings import build_assessment
from console.backend.runs.proof import verify_proof_bundle


class LocalGatewayExportTests(unittest.TestCase):
    def test_seals_agent_transport_with_run_id_and_manifest(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            evidence = seal_gateway_export(root, "run-1", [{
                "action_id": "a-1",
                "action": {"method": "GET", "url": "http://target.local/", "status_code": 200},
            }])
            event = json.loads((root / "gateway-export/events.jsonl").read_text().splitlines()[0])
            manifest = json.loads((root / "gateway-export/manifest.json").read_text())
            self.assertEqual(evidence["run_id"], "run-1")
            self.assertEqual(event["action_id"], "a-1")
            self.assertFalse(event["independent"])
            self.assertEqual(manifest["run_id"], "run-1")
            self.assertEqual(manifest["files"][0]["path"], "events.jsonl")

    def test_assessment_proof_binds_the_same_gateway_evidence(self):
        gateway = {"run_id": "run-1", "events": [{"event_id": "gateway-1"}], "manifest": {}}
        assessment, agent_events = build_assessment(
            [{"title": "Finding", "cwe_id": "CWE-79"}],
            [{"event": "finding", "finding": {"title": "Finding"}}],
            gateway_evidence=gateway,
        )
        self.assertTrue(verify_proof_bundle(assessment["proof_bundle"], {
            "evidence": gateway, "agent_events": agent_events,
        }))


if __name__ == "__main__":
    unittest.main()
