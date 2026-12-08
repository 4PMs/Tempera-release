"""Stop a Run, then send it a message: the same Run continues from what it had saved.

A real child process stands in for the agent, so the stop path (status "stopping" at once, "stopped" as soon as the process is
gone, before the slow clean-up) and the follow-up path (add_prompt re-launches the same task directory) run for real.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from console.backend.runs import local_orchestrator
from console.backend.runs.local_orchestrator import LocalOrchestrator

RUN = "ef" * 16


def _state(root: Path) -> str:
    return json.loads((root / "status.json").read_text(encoding="utf-8"))["state"]


def _wait(predicate, seconds: float = 20.0) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        if predicate():
            return True
        time.sleep(0.1)
    return False


class StopThenContinue(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.root = base / "runs" / RUN
        task = self.root / "agent" / "runs" / "t1"
        task.mkdir(parents=True)
        config = {"target": {"url": "http://127.0.0.1:9"}, "goal": {"description": "first", "goals": ["first"]}, "language": "ko"}
        config_path = self.root / "agent-config.json"
        config_path.write_text(json.dumps(config), encoding="utf-8")
        (task / "run.json").write_text(json.dumps({"config_sha256": hashlib.sha256(config_path.read_bytes()).hexdigest()}), encoding="utf-8")
        (self.root / "config.json").write_text(json.dumps({"target_url": "http://127.0.0.1:9"}), encoding="utf-8")
        # The orchestrator is built first: at start-up it closes any Run it finds "running" without a process (that is its job).
        with mock.patch.object(local_orchestrator.GatewayControllerClient, "from_environment", return_value=None):
            self.orchestrator = LocalOrchestrator(base / "runs", base / "keys")
        (self.root / "status.json").write_text(json.dumps({"run_id": RUN, "state": "running", "started_at": "2026-01-01T00:00:00Z"}), encoding="utf-8")
        (self.root / "result.json").write_text(json.dumps({"run_id": RUN, "status": "running", "findings": []}), encoding="utf-8")
        self.process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"], cwd=str(self.root))
        self.addCleanup(lambda: self.process.poll() is None and self.process.kill())
        self.orchestrator._jobs[RUN] = {"process": self.process, "root": self.root, "started_at": "2026-01-01T00:00:00Z",
                                        "idempotency_key": None, "review": None, "provider_key": None}
        threading.Thread(target=self.orchestrator._finish, args=(RUN,), daemon=True).start()

    def test_stop_is_recorded_at_once_and_ends_as_stopped(self):
        started = time.time()
        reply = self.orchestrator.stop(RUN)
        self.assertEqual(reply["status"], "stopping")
        self.assertEqual(_state(self.root), "stopping")        # not "running" while the process is being ended
        self.assertTrue(_wait(lambda: _state(self.root) == "stopped"), _state(self.root))
        self.assertLess(time.time() - started, 15)
        self.assertIsNotNone(self.process.poll())

    def test_a_message_after_stop_continues_the_same_run_from_what_it_saved(self):
        self.orchestrator.stop(RUN)
        self.assertTrue(_wait(lambda: _state(self.root) == "stopped"))
        self.assertTrue(_wait(lambda: json.loads((self.root / "result.json").read_text(encoding="utf-8")).get("status") == "stopped"))
        with mock.patch.object(self.orchestrator, "_launch") as launch:
            reply = self.orchestrator.add_prompt(RUN, ".env 핵심적으로 파봐")
        self.assertEqual(reply, {"run_id": RUN, "status": "running"})
        # the same Run, resumed from its own task directory, with the new message as the goal
        self.assertEqual(launch.call_args.args[0], RUN)
        self.assertEqual(launch.call_args.kwargs["resume_dir"], self.root / "agent" / "runs" / "t1")
        config = json.loads((self.root / "agent-config.json").read_text(encoding="utf-8"))
        self.assertEqual(config["goal"]["goals"], [".env 핵심적으로 파봐"])
        self.assertEqual(config["continuation_instruction"], ".env 핵심적으로 파봐")
        self.assertEqual(_state(self.root), "running")
        # the result at the moment of the stop is archived, and the task directory (the agent's memory) is untouched
        history = (self.root / "agent" / "continuation-history.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(json.loads(history[-1])["status"], "stopped")
        self.assertTrue((self.root / "agent" / "runs" / "t1" / "run.json").is_file())

    def test_a_message_while_it_is_still_stopping_is_refused_not_lost(self):
        (self.root / "status.json").write_text(json.dumps({"run_id": RUN, "state": "stopping"}), encoding="utf-8")
        with self.assertRaises(ValueError):
            self.orchestrator.add_prompt(RUN, "지금 보내면")

    def test_stop_signals_task_db_and_followup_restores_created_state(self):
        import sqlite3
        from contextlib import closing
        db_path = self.root / "agent" / "runs" / "t1" / "tasks.sqlite3"
        with closing(sqlite3.connect(db_path)) as db, db:
            db.execute("CREATE TABLE tasks (id INTEGER PRIMARY KEY, status TEXT, pause_generation INTEGER DEFAULT 0)")
            db.execute("INSERT INTO tasks (id, status, pause_generation) VALUES (1, 'created', 0)")
        self.orchestrator.stop(RUN)
        with closing(sqlite3.connect(db_path)) as db:
            row = db.execute("SELECT status, pause_generation FROM tasks WHERE id=1").fetchone()
        self.assertEqual(row, ("paused", 1))
        self.assertTrue(_wait(lambda: _state(self.root) == "stopped"))
        self.assertTrue(_wait(lambda: json.loads((self.root / "result.json").read_text(encoding="utf-8")).get("status") == "stopped"))
        with mock.patch.object(self.orchestrator, "_launch"):
            self.orchestrator.add_prompt(RUN, "다시 계속 진행")
        with closing(sqlite3.connect(db_path)) as db:
            row = db.execute("SELECT status FROM tasks WHERE id=1").fetchone()
        self.assertEqual(row, ("created",))


if __name__ == "__main__":
    unittest.main()
