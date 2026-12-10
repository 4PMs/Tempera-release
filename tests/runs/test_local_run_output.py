"""A Run whose agent prints more than a pipe holds must still finish.

The agent's `--json` result is read only after the process exits, so its output must never block on the reader."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from console.backend.runs import local_orchestrator
from console.backend.runs.loader import RunLoader
from console.backend.runs.local_orchestrator import LocalOrchestrator


class ActionTimes(unittest.TestCase):
    def test_each_action_keeps_the_time_its_tool_call_ran_not_one_stamped_at_finalize(self):
        """The analysis page measures each action as the gap to the next one, so the steps must not share a timestamp."""
        events = [
            {"event": "tool_call", "timestamp": "2026-12-09T05:20:21+00:00", "action": {"action_key": "a-1"}},
            {"event": "tool_call", "timestamp": "2026-12-09T05:21:40+00:00", "action": {"action_key": "a-2"}},
            {"event": "finding", "timestamp": "2026-12-09T05:27:53+00:00"},
            {"event": "tool_call", "action": {"action_key": "no-time"}},
        ]
        times = local_orchestrator.action_times_from_events(events)
        self.assertEqual(times, {"a-1": "2026-12-09T05:20:21+00:00", "a-2": "2026-12-09T05:21:40+00:00"})
        self.assertNotEqual(times["a-1"], times["a-2"])


class GatewayUpstream(unittest.TestCase):
    def test_a_target_with_a_path_gives_the_gateway_its_origin_only(self):
        client = mock.MagicMock()
        client.start.return_value = {"gateway_url": "http://127.0.0.1:8080", "gateway_control_token": "t"}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(
                local_orchestrator.GatewayControllerClient, "from_environment", return_value=client):
            root = Path(tmp)
            (root / "agent-config.json").write_text(json.dumps({"target": {"url": "http://127.0.0.1:9/app/"}}), encoding="utf-8")
            (root / "config.json").write_text("{}", encoding="utf-8")
            LocalOrchestrator(root / "runs", root / "keys")._ensure_gateway_session("r", root)
        self.assertEqual(client.start.call_args.args[1], "http://127.0.0.1:9")


class RestartWithARunningRun(unittest.TestCase):
    def test_the_console_still_starts_when_the_gateway_controller_is_not_up_yet(self):
        """The controller starts after the Console is healthy, so a Run that was running at shutdown cannot be re-attached at start-up.
        That must not stop the Console from starting: the Run is recorded as interrupted and keeps everything it saved."""
        import httpx
        client = mock.MagicMock()
        client.start.side_effect = httpx.ConnectError("Connection refused")
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"TEMPERA_RESUME_RUNS_ON_START": "1"}), mock.patch.object(
                local_orchestrator.GatewayControllerClient, "from_environment", return_value=client):
            runs = Path(tmp) / "runs"
            root = runs / ("ab" * 16)
            (root / "agent" / "runs" / "t1").mkdir(parents=True)
            (root / "agent" / "runs" / "t1" / "run.json").write_text("{}", encoding="utf-8")
            (root / "agent-config.json").write_text(json.dumps({"target": {"url": "http://127.0.0.1:9"}}), encoding="utf-8")
            (root / "config.json").write_text("{}", encoding="utf-8")
            (root / "status.json").write_text(json.dumps({"run_id": root.name, "state": "running"}), encoding="utf-8")
            (root / "facts.txt").write_text("saved", encoding="utf-8")
            LocalOrchestrator(runs, Path(tmp) / "keys")          # must not raise
            status = json.loads((root / "status.json").read_text(encoding="utf-8"))
            self.assertEqual((status["state"], status["termination"]["reason"]), ("failed", "interrupted"))
            result = json.loads((root / "result.json").read_text(encoding="utf-8"))
            self.assertEqual((result["status"], result["termination"]["reason"]), ("failed", "interrupted"))
            self.assertEqual((root / "facts.txt").read_text(encoding="utf-8"), "saved")
            client.close.assert_called()


    def test_a_restart_does_not_resume_a_run_unless_asked_to(self):
        """A new Docker build must not start sending traffic to the target again by itself."""
        for state, expected in (("running", ("failed", "interrupted")), ("stopping", ("stopped", "operator_stopped"))):
            with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {}, clear=False), \
                    mock.patch.object(local_orchestrator.LocalOrchestrator, "_launch") as launch:
                os.environ.pop("TEMPERA_RESUME_RUNS_ON_START", None)
                runs = Path(tmp) / "runs"
                root = runs / ("cd" * 16)
                (root / "agent" / "runs" / "t1").mkdir(parents=True)
                (root / "agent" / "runs" / "t1" / "run.json").write_text("{}", encoding="utf-8")
                (root / "agent-config.json").write_text("{}", encoding="utf-8")
                (root / "status.json").write_text(json.dumps({"run_id": root.name, "state": state}), encoding="utf-8")
                LocalOrchestrator(runs, Path(tmp) / "keys")
                status = json.loads((root / "status.json").read_text(encoding="utf-8"))
                self.assertEqual((status["state"], status["termination"]["reason"]), expected)
                launch.assert_not_called()

    def test_a_terminal_status_wins_over_a_stale_running_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            runs = Path(tmp) / "runs"
            root = runs / ("ab" * 16)
            root.mkdir(parents=True)
            (root / "config.json").write_text(json.dumps({"run_profile": "assessment"}), encoding="utf-8")
            (root / "status.json").write_text(json.dumps({"state": "failed", "execution": {"status": "failed"}}), encoding="utf-8")
            (root / "result.json").write_text(json.dumps({"status": "running"}), encoding="utf-8")
            self.assertEqual(RunLoader(runs).load_summary(root).status, "failed")

    def test_the_gateway_session_of_an_interrupted_run_is_closed_before_a_new_one_starts(self):
        client = mock.MagicMock()
        client.start.return_value = {"gateway_url": "http://127.0.0.1:8080", "gateway_control_token": "t"}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(
                local_orchestrator.GatewayControllerClient, "from_environment", return_value=client), mock.patch.object(
                local_orchestrator, "independent_gateway_evidence") as settle:
            runs = Path(tmp) / "runs"
            old = runs / ("cd" * 16)
            old.mkdir(parents=True)
            (old / "agent-config.json").write_text("{}", encoding="utf-8")
            (old / "status.json").write_text(json.dumps({"state": "failed", "termination": {"reason": "interrupted"}}), encoding="utf-8")
            done = runs / ("ef" * 16)                                     # an ordinary failure is closed by its own Run, not here
            done.mkdir(parents=True)
            (done / "agent-config.json").write_text("{}", encoding="utf-8")
            (done / "status.json").write_text(json.dumps({"state": "failed", "termination": {"reason": "agent_error"}}), encoding="utf-8")
            new = Path(tmp) / "new"
            new.mkdir()
            (new / "agent-config.json").write_text(json.dumps({"target": {"url": "http://127.0.0.1:9"}}), encoding="utf-8")
            (new / "config.json").write_text("{}", encoding="utf-8")
            orchestrator = LocalOrchestrator(runs, Path(tmp) / "keys")
            orchestrator._ensure_gateway_session("new-run", new)
            orchestrator._ensure_gateway_session("another", new)          # settled once, not on every Run
        self.assertEqual([call.args[1] for call in settle.call_args_list], [old.name])
        self.assertTrue(client.start.called)


class EndingAPausedRun(unittest.TestCase):
    def test_run_end_on_a_paused_run_closes_it_expires_its_approvals_and_frees_the_gateway(self):
        client = mock.MagicMock()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(
                local_orchestrator.GatewayControllerClient, "from_environment", return_value=client), mock.patch.object(
                local_orchestrator, "independent_gateway_evidence",
                return_value={"status": "finalized", "manifest": {}, "events": []}) as sealed, mock.patch.object(
                local_orchestrator, "close_run_evidence") as closure:
            runs = Path(tmp) / "runs"
            root = runs / ("ab" * 16)
            task = root / "agent" / "runs" / "t1"
            task.mkdir(parents=True)
            (root / "status.json").write_text(json.dumps({"run_id": root.name, "state": "paused"}), encoding="utf-8")
            (root / "result.json").write_text(json.dumps({"status": "paused", "findings": ["kept"]}), encoding="utf-8")
            import sqlite3
            from contextlib import closing
            with closing(sqlite3.connect(task / "tasks.sqlite3")) as db:
                db.execute("CREATE TABLE intercept_pending (id INTEGER PRIMARY KEY, state TEXT, decided_at TEXT, decided_by TEXT)")
                db.execute("INSERT INTO intercept_pending(state) VALUES ('pending')")
                db.commit()
            orchestrator = LocalOrchestrator(runs, Path(tmp) / "keys")
            answer = orchestrator.stop(root.name)
            self.assertEqual(answer["status"], "stopped")
            status = json.loads((root / "status.json").read_text(encoding="utf-8"))
            result = json.loads((root / "result.json").read_text(encoding="utf-8"))
            self.assertEqual((status["state"], status["termination"]["reason"]), ("stopped", "operator_stopped"))
            self.assertEqual(result["findings"], ["kept"])                      # what the Run had found is kept
            with closing(sqlite3.connect(task / "tasks.sqlite3")) as db:
                self.assertEqual(db.execute("SELECT state, decided_by FROM intercept_pending").fetchone(), ("expired", "system"))
            sealed.assert_called_once()
            closure.assert_called_once()
            client.close.assert_called()


    def test_the_proof_bundle_of_a_run_ended_from_pause_matches_the_evidence_sealed_at_the_end(self):
        """The bundle made when the Run was paused was bound to the evidence as it was then. Ending the Run seals the real evidence, so the
        bundle has to be rebuilt, or the result page reports the Run's evidence bundle as failing its integrity check."""
        from console.backend.runs.proof import verify_proof_bundle
        real = {"status": "finalized", "manifest": {"event_count": 7}, "events": [{"seq": 0, "url": "http://t/app/metrics"}]}
        client = mock.MagicMock()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(
                local_orchestrator.GatewayControllerClient, "from_environment", return_value=client), mock.patch.object(
                local_orchestrator, "independent_gateway_evidence", return_value=real), mock.patch.object(
                local_orchestrator, "close_run_evidence"):
            runs = Path(tmp) / "runs"
            root = runs / ("cd" * 16)
            (root / "agent" / "runs" / "t1").mkdir(parents=True)
            finding = {"name": "Metrics exposed", "severity": "medium", "summary": "metrics are public"}
            events = [{"event": "finding", "finding": finding, "content": "metrics are public", "timestamp": "2026-12-02T00:00:00+00:00"}]
            (root / "agent" / "events.jsonl").write_text("".join(json.dumps(e) + chr(10) for e in events), encoding="utf-8")
            (root / "status.json").write_text(json.dumps({"run_id": root.name, "state": "paused"}), encoding="utf-8")
            placeholder = {"run_id": root.name, "status": "open", "source": "gateway", "independent": False, "manifest": {}, "events": []}
            assessment, agent_events = local_orchestrator.build_assessment([finding], events, gateway_evidence=placeholder)
            stale = {"status": "paused", "findings": [finding], "evidence": placeholder, "assessment": assessment, "agent_events": agent_events}
            (root / "result.json").write_text(json.dumps(stale), encoding="utf-8")
            self.assertTrue(verify_proof_bundle(assessment["proof_bundle"], stale))        # valid against the placeholder it was made for
            LocalOrchestrator(runs, Path(tmp) / "keys").stop(root.name)
            final = json.loads((root / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(final["evidence"], real)
            self.assertTrue(verify_proof_bundle(final["assessment"]["proof_bundle"], final))   # and against the real one after the end
            self.assertFalse(verify_proof_bundle(assessment["proof_bundle"], final))           # the old bundle would not have been


class WhichApprovalTheControlOffers(unittest.TestCase):
    def test_with_two_waiting_actions_the_control_offers_the_oldest_the_page_shows(self):
        import sqlite3
        from contextlib import closing
        with tempfile.TemporaryDirectory() as tmp:
            runs = Path(tmp) / "runs"
            root = runs / ("ab" * 16)
            task = root / "agent" / "runs" / "t1"
            task.mkdir(parents=True)
            orchestrator = LocalOrchestrator(runs, Path(tmp) / "keys")      # start-up settles Runs it finds "running"; this one appears after
            task.mkdir(parents=True, exist_ok=True)
            (root / "status.json").write_text(json.dumps({"run_id": root.name, "state": "running"}), encoding="utf-8")
            with closing(sqlite3.connect(task / "tasks.sqlite3")) as db:
                db.execute("CREATE TABLE intercept_pending (id INTEGER PRIMARY KEY, intent_id INTEGER, state TEXT, action_summary TEXT, "
                           "created_at TEXT, decided_at TEXT, reason TEXT, decided_by TEXT, human_only INTEGER)")
                for row_id in (1, 2):
                    db.execute("INSERT INTO intercept_pending(id,intent_id,state,human_only) VALUES (?,?, 'pending', 1)", (row_id, row_id))
                db.commit()
            control = orchestrator.control(root.name)
        # the page shows the oldest pending card and enables its buttons only when the control names that same one
        self.assertEqual((control["pending"]["step"], control["pending"]["approval_id"], control["pending"]["count"]), (1, "ap-1", 2))


class IdempotentStart(unittest.TestCase):
    def test_the_same_key_returns_the_run_it_already_started(self):
        script = "import time; time.sleep(0.2)"
        popen = local_orchestrator.subprocess.Popen
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(
                local_orchestrator.subprocess, "Popen",
                lambda command, **kwargs: popen([sys.executable, "-c", script], **kwargs)):
            orchestrator = LocalOrchestrator(Path(tmp) / "runs", Path(tmp) / "keys")
            request = {"target_url": "http://127.0.0.1:9", "provider": "ollama", "model": "m",
                       "initial_instruction": "review"}
            first = orchestrator.start(request, idempotency_key="same-key")
            second = orchestrator.start(request, idempotency_key="same-key")
            self.assertEqual(first["run_id"], second["run_id"])
            self.assertEqual(len(list((Path(tmp) / "runs").iterdir())), 1)
            # Windows keeps the log handle open until the child exits; let it
            # close before TemporaryDirectory removes the tree.
            for job in orchestrator._jobs.values():
                job["process"].wait(timeout=5)


class LargeOutput(unittest.TestCase):
    def test_a_large_agent_result_does_not_leave_the_run_running(self):
        script = ("import json;print(json.dumps({'engine':'t','task_id':1,'status':'done','facts':['x'*1000]*500}))")
        popen = local_orchestrator.subprocess.Popen
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(
                local_orchestrator.subprocess, "Popen",
                lambda command, **kwargs: popen([sys.executable, "-c", script], **kwargs)):
            orchestrator = LocalOrchestrator(Path(tmp) / "runs", Path(tmp) / "keys")
            run_id = orchestrator.start({"target_url": "http://127.0.0.1:9", "provider": "ollama", "model": "m",
                                         "initial_instruction": "review"})["run_id"]
            status_path = Path(tmp) / "runs" / run_id / "status.json"
            deadline = time.time() + 30
            while time.time() < deadline:
                try:
                    state = json.loads(status_path.read_text(encoding="utf-8"))["state"]
                except ValueError:
                    state = None
                if state not in (None, "running"):
                    break
                time.sleep(0.2)
            process = orchestrator._jobs[run_id]["process"]
            if process.poll() is None:
                process.kill()
                process.wait()
            self.assertEqual(state, "completed")


if __name__ == "__main__":
    unittest.main()
