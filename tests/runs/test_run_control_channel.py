"""Tests for RunControlChannel, AbortCause, PreToolUse steer interception, delete barrier, and atomic steer+resume."""
from __future__ import annotations

import json
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from console.backend.runs import local_orchestrator
from console.backend.runs.local_orchestrator import LocalOrchestrator
from tempera.agent.constraints import WorkerConstraintReviewer
from tempera.agent.provider import DeepSeekProvider, PlannerProviderCancelledError
from tempera.agents.pentest.agent import PentestAgent
from tempera.orchestration.control import AbortCause, RunControlChannel
from tempera.orchestration.coordinator import PlanResult, TaskCoordinator, WorkerContext
from tempera.storage.task_store import TaskStore


class _Alive:
    def poll(self):
        return None


class RunControlChannelTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.endpoint_file = Path(self.tmp.name) / "control-endpoint.json"

    def _post(self, url: str, token: str, payload: dict | None = None) -> tuple[int, dict]:
        req = urllib.request.Request(
            url,
            data=json.dumps(payload or {}).encode("utf-8"),
            method="POST",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=2.0) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def test_http_control_requires_auth_and_triggers_steer_and_pause(self):
        channel = RunControlChannel(self.endpoint_file)
        self.addCleanup(channel.close)
        info = json.loads(self.endpoint_file.read_text(encoding="utf-8"))

        with self.assertRaises(urllib.error.HTTPError) as unauthorized:
            self._post(info["url"] + "/control/pause", "wrong-token")
        self.assertEqual(unauthorized.exception.code, 401)

        code, body = self._post(info["url"] + "/control/steer", info["token"], {"text": "focus on /admin"})
        self.assertEqual(code, 200)
        self.assertTrue(body["ok"])
        self.assertTrue(channel.has_steer())
        self.assertEqual(channel.drain_steers(), ["focus on /admin"])
        self.assertFalse(channel.has_steer())

        code, body = self._post(info["url"] + "/control/pause", info["token"])
        self.assertEqual(code, 200)
        self.assertTrue(channel.is_cancelled())
        self.assertEqual(channel.abort_cause(), AbortCause.PAUSED_BY_USER)

        channel.close()
        self.assertFalse(self.endpoint_file.exists())

    def test_http_stop_sets_stopped_abort_cause(self):
        channel = RunControlChannel(self.endpoint_file)
        self.addCleanup(channel.close)
        info = json.loads(self.endpoint_file.read_text(encoding="utf-8"))

        code, body = self._post(info["url"] + "/control/stop", info["token"])
        self.assertEqual(code, 200)
        self.assertEqual(body["cause"], "stopped_by_user")
        self.assertTrue(channel.is_cancelled())
        self.assertEqual(channel.abort_cause(), AbortCause.STOPPED_BY_USER)


class PreToolUseSteerInterceptionTest(unittest.TestCase):
    def test_pentest_agent_stops_before_dispatch_when_steer_queued(self):
        channel = RunControlChannel()
        dispatcher = mock.MagicMock()
        reviewer = mock.MagicMock()

        def arrive_mid_step(*args, **kwargs):
            channel.push_steer("switch target path to /api")
            return True

        reviewer.allows.side_effect = arrive_mid_step
        agent = PentestAgent(
            task_id=1,
            task_assets=["http://target.local"],
            scope={"allow_hosts": ["target.local"]},
            dispatcher=dispatcher,
            record_observation=mock.MagicMock(),
            constraint_reviewer=reviewer,
            prior_observations=lambda: [],
        )
        ctx = WorkerContext(
            task_id=1,
            intent_id=10,
            owner="worker-1",
            pause_generation=0,
            _active=lambda: True,
            _control=channel,
        )
        intent = {"id": 10, "text": json.dumps({"kind": "http_get", "method": "GET", "url": "http://target.local/login", "purpose": "check"})}
        result = agent.execute({"task_id": 1}, intent, ctx)
        self.assertEqual(result.state, "stopped")
        self.assertEqual(result.completion_reason, "steered_by_operator")
        dispatcher.dispatch.assert_not_called()


class OrchestratorBarrierAndSteerResumeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        with mock.patch.object(local_orchestrator.GatewayControllerClient, "from_environment", return_value=None):
            self.orchestrator = LocalOrchestrator(base / "runs", base / "keys")
        self.run_id = "ab" * 16
        self.root = base / "runs" / self.run_id
        task_dir = self.root / "agent" / "runs" / "t1"
        task_dir.mkdir(parents=True)
        (task_dir / "run.json").write_text(json.dumps({"run_id": self.run_id}), encoding="utf-8")
        (self.root / "config.json").write_text(json.dumps({"target_url": "http://target.local"}), encoding="utf-8")
        (self.root / "status.json").write_text(json.dumps({"run_id": self.run_id, "state": "paused"}), encoding="utf-8")
        store = TaskStore(task_dir / "tasks.sqlite3")
        store.create("assessment", "assess")
        store.pause(1)

    def test_delete_barrier_blocks_concurrent_control(self):
        self.assertTrue(self.orchestrator.begin_delete(self.run_id))
        try:
            with self.assertRaises(ValueError):
                self.orchestrator.pause(self.run_id)
            with self.assertRaises(ValueError):
                self.orchestrator.steer(self.run_id, "focus /admin")
            with self.assertRaises(ValueError):
                self.orchestrator.resume(self.run_id)
        finally:
            self.orchestrator.end_delete(self.run_id)

    def test_steer_with_auto_resume_atomically_resumes_paused_run(self):
        with mock.patch.object(self.orchestrator, "_launch") as launch:
            reply = self.orchestrator.steer(self.run_id, "focus /admin", state="paused", auto_resume=True)
        self.assertEqual(reply["status"], "queued")
        self.assertTrue(reply["resumed"])
        self.assertEqual(reply["run_state"], "running")
        launch.assert_called_once()

    def test_add_prompt_on_paused_run_auto_resumes_atomically(self):
        with mock.patch.object(self.orchestrator, "_launch") as launch:
            reply = self.orchestrator.add_prompt(self.run_id, "focus /api")
        self.assertEqual(reply["status"], "queued")
        self.assertTrue(reply["resumed"])
        self.assertEqual(reply["run_state"], "running")
        launch.assert_called_once()

    def test_resume_is_idempotent_when_already_running(self):
        (self.root / "status.json").write_text(json.dumps({"run_id": self.run_id, "state": "running"}), encoding="utf-8")
        self.orchestrator._jobs[self.run_id] = {"process": _Alive(), "root": self.root}
        view = self.orchestrator.resume(self.run_id)
        self.assertEqual(view["status"], "running")


class InFlightLlmCancellationTest(unittest.TestCase):
    def test_provider_aborts_blocking_request_immediately_on_cancel(self):
        import threading
        import time

        channel = RunControlChannel()
        provider = DeepSeekProvider(api_key="test-key", control=channel)
        release = threading.Event()
        entered = threading.Event()

        def slow_post(*args, **kwargs):
            entered.set()
            release.wait(timeout=10.0)
            return mock.MagicMock()

        started = time.monotonic()
        with mock.patch("tempera.agent.provider.requests.post", side_effect=slow_post):
            def cancel_soon():
                entered.wait(timeout=2.0)
                channel.cancel(AbortCause.PAUSED_BY_USER)

            threading.Thread(target=cancel_soon, daemon=True).start()
            with self.assertRaises(PlannerProviderCancelledError):
                provider.generate(system_prompt="s", user_prompt="u")
        elapsed = time.monotonic() - started
        release.set()
        self.assertLess(elapsed, 1.5)

    def test_coordinator_requeues_steer_when_planner_cancelled_in_flight(self):
        import threading

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "tasks.sqlite3"
            store = TaskStore(db_path)
            task_id = store.create("assessment", "assess")
            store.admit(task_id, ready=True)
            store.bootstrap(task_id, goals=["g"])
            steer_id = store.add_instruction(task_id, "focus /admin")

            channel = RunControlChannel()
            entered = threading.Event()

            def slow_planner(state):
                entered.set()
                while not channel.is_cancelled():
                    threading.Event().wait(0.02)
                raise PlannerProviderCancelledError("cancelled")

            coord = TaskCoordinator(store, slow_planner, lambda s, i, c=None: None, control=channel)

            def cancel_soon():
                entered.wait(timeout=2.0)
                channel.cancel(AbortCause.PAUSED_BY_USER)

            threading.Thread(target=cancel_soon, daemon=True).start()
            status = coord.run(task_id)
            self.assertEqual(status, "paused")
            with store._connect(write=False) as db:
                row = db.execute("SELECT state FROM operator_instructions WHERE id=?", (steer_id,)).fetchone()
            self.assertEqual(row["state"], "queued")


if __name__ == "__main__":
    unittest.main()
