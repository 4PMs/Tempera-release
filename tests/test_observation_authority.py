import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from services.console.runs.goal_score import score_goal


SCENARIO = {
    "document": {
        "goal": {
            "success_when": {
                "kind": "web",
                "action": "request",
                "attributes": {"path": "/admin", "status_code": 200},
            }
        }
    }
}


class ObservationAuthorityTests(unittest.TestCase):
    def score(self, events: list[dict]) -> dict:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            run = root / "run-1"
            run.mkdir()
            data = b"".join(json.dumps(event).encode() + b"\n" for event in events)
            (run / "events.jsonl").write_bytes(data)
            manifest = {"files": [{"path": "events.jsonl", "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}]}
            return score_goal(
                run_id="run-1", status="completed", scenario=SCENARIO,
                evidence={"sources": {"gateway": {"manifest": manifest}}}, runs_dir=root,
            )

    def test_agent_declaration_cannot_score_goal(self):
        result = self.score([{
            "run_id": "run-1", "kind": "web", "action": "request",
            "attributes": {"path": "/admin", "status_code": 200},
            "source": "attacker", "claim": "declared",
        }])
        self.assertEqual(result["verdict"], "not_met")
        self.assertFalse(result["goal_met"])

    def test_independent_observation_can_score_goal(self):
        result = self.score([{
            "run_id": "run-1", "kind": "web", "action": "request",
            "attributes": {"path": "/admin", "status_code": 200, "observed_by": "gateway"},
            "observed_by": "gateway", "source": "gateway", "claim": "observation",
        }])
        self.assertEqual(result["verdict"], "met")
        self.assertTrue(result["goal_met"])


if __name__ == "__main__":
    unittest.main()
