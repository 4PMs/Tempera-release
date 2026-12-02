"""A Run whose agent prints more than a pipe holds must still finish.

The agent's `--json` result is read only after the process exits, so its output must never block on the reader."""
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from console.backend.runs import local_orchestrator
from console.backend.runs.local_orchestrator import LocalOrchestrator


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
