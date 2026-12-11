"""The Console's orchestration view of a real run: real runner, planner, scheduler (2 workers), store; scripted model.
Everything asserted here is read back from files the run itself wrote."""
import importlib
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from console.backend.runs import orchestration_view
from tests.agent.test_planner_intent_contracts import PlannerContracts, get


class Capture(PlannerContracts):
    for _n in [n for n in dir(PlannerContracts) if n.startswith("test_")]:
        locals()[_n] = None
    del _n

    def run_once(self):
        return self.scenario(lambda b: [[
            get(b, "/metrics", intent_id="first", completion_conditions=["status_code:200"]),
            get(b, "/fixtures/probe", intent_id="second", depends_on=["first"]),
            get(b, "/metrics?x=1", intent_id="third", completion_conditions=["status_code:404"])]],
            runtime={"worker_count": 2})


class OrchestrationView(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.capture = Capture()
        cls.capture.setUp = lambda: None
        cls.result = cls.capture.run_once()
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name) / "RUNS" / "orch-fixture-1"
        (cls.root / "agent" / "runs").mkdir(parents=True)
        shutil.copytree(cls.result["run_dir"], cls.root / "agent" / "runs" / Path(cls.result["run_dir"]).name)
        cls.view = orchestration_view.build(cls.root)

    @classmethod
    def tearDownClass(cls):
        cls.capture.doCleanups()
        cls.tmp.cleanup()

    def intent(self, name):
        return next(i for i in self.view["intents"] if i["intent_id"] == name)

    def test_workers_dependencies_and_real_times(self):
        self.assertTrue(self.view["available"] and self.view["finished"])
        self.assertEqual(self.view["worker_count"], 2)
        second = self.intent("second")
        self.assertEqual(second["depends_on"], ["first"])
        first = self.intent("first")
        self.assertTrue(first["worker"] and first["started_at"] and first["ended_at"])
        self.assertLessEqual(first["ended_at"], second["started_at"])          # the successor started after its predecessor ended
        self.assertEqual({w["worker"] for w in self.view["workers"]}, {i["worker"] for i in self.view["intents"] if i["worker"]})

    def test_completion_verification_is_shown_per_intent_and_apart_from_finding_verification(self):
        self.assertEqual(self.intent("first")["execution"], "done")
        self.assertTrue(self.intent("first")["completion"]["complete"])
        third = self.intent("third")
        self.assertEqual(third["execution"], "blocked")
        self.assertFalse(third["completion"]["complete"])
        self.assertEqual(third["status_reason"], "completion_conditions_not_met")
        self.assertTrue(third["observation_ids"])                              # the partial observation is still attached
        self.assertNotIn("finding_verification", third)

    def test_observations_carry_evidence_hashes_and_termination_is_the_stored_reason(self):
        self.assertTrue(all(o["evidence_sha256"] for o in self.view["observations"] if o["observation_status"] == "observed"))
        self.assertTrue(all(o["response_source"] == "target" for o in self.view["observations"] if o["observation_status"] == "observed"))
        self.assertTrue(all(o["communication_status"] == "response_received" for o in self.view["observations"] if o["observation_status"] == "observed"))
        self.assertTrue(all(o["filter_status"] == "filtered" for o in self.view["observations"] if o["observation_status"] == "observed"))
        self.assertEqual(self.view["termination"]["reason"], self.result["termination_reason"])
        self.assertIsNone(self.view["model_usage"]["per_worker"])               # workers make no model call; not invented

    def test_pipeline_does_not_claim_unobserved_revalidation(self):
        pipeline = {item["id"]: item["status"] for item in self.view["pipeline"]}
        self.assertEqual(pipeline["evidence"], "completed")
        self.assertEqual(pipeline["report"], "completed")
        self.assertEqual(pipeline["revalidation"], "not_started")

    def test_a_run_without_task_data_says_so(self):
        with tempfile.TemporaryDirectory() as empty:
            self.assertEqual(orchestration_view.build(Path(empty)), {"available": False, "reason": "no_task_data"})

    def test_live_worker_observations_are_visible_without_claiming_the_run_finished(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run_dir = root / "agent" / "runs" / "live"
            run_dir.mkdir(parents=True)
            (run_dir / "tasks.sqlite3").touch()
            (run_dir / "worker-observations.jsonl").write_text(json.dumps({
                "observation_id": "obs-live-1", "intent_id": 1, "tool": "scoped_http_get",
                "target": "http://target.test/", "outcome": "success", "observation_status": "observed",
                "source": "action_boundary", "status_code": 200,
            }) + "\n", encoding="utf-8")
            view = orchestration_view.build(root)
        self.assertFalse(view["finished"])
        self.assertEqual([item["observation_id"] for item in view["observations"]], ["obs-live-1"])
        self.assertIsNone(view["agents"])
        self.assertIsNone(view["progress"])
        pipeline = {item["id"]: item["status"] for item in view["pipeline"]}
        self.assertEqual((pipeline["evidence"], pipeline["cleanup"], pipeline["report"]),
                         ("completed", "pending", "pending"))

    def test_the_console_api_serves_the_same_view(self):
        os.environ.pop("TEMPERA_COORDINATOR_URL", None)
        with tempfile.TemporaryDirectory() as state:
            for key in ("STATE", "INPUT", "KEYS"):
                os.environ["TEMPERA_" + key] = str(Path(state) / key)
            app = importlib.reload(importlib.import_module("console.backend.app"))
            with patch.object(app, "RUNS", self.root.parent), TestClient(app.app) as client:
                body = client.get("/api/runs/orch-fixture-1/orchestration").json()
        self.assertEqual(body["worker_count"], 2)
        self.assertEqual([i["intent_id"] for i in body["intents"]], [i["intent_id"] for i in self.view["intents"]])


if __name__ == "__main__":
    unittest.main()
