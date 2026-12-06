"""A Run that hits its time limit must report it honestly: not as the goal being met, and not as the absence of
a vulnerability -- the goal stays open and the termination reason says the limit was reached, not that the
assessment concluded. Real run_assessment, a real TaskStore and coordinator, a harmless local HTTP target; only
the model is scripted, to force a deterministic timeout without a long-running test.
"""
import json
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import yaml


class _Target(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *args):
        pass


class RuntimeLifecycleTimeout(unittest.TestCase):
    def test_a_run_that_hits_its_deadline_never_reports_the_goal_as_met(self):
        from tempera.agent.runner import run_assessment
        from tempera_agent_cli.cli import _inspect_loaded

        server = ThreadingHTTPServer(("127.0.0.1", 0), _Target)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_address[1]}"

        class Model:
            model = "scripted"
            n = 0

            def generate(self, system_prompt, user_prompt, max_tokens=None, tools=None, **kw):
                # Every call is slow enough that, combined with max_run_seconds=1 below, the coordinator's next
                # poll always finds the deadline already passed -- a deterministic timeout, not a race on real
                # wall-clock speed.
                time.sleep(1.2)
                usage = {"prompt_tokens": 5, "completion_tokens": 2}
                if "customer's assessment goal" in system_prompt:
                    # No observation ever satisfies this goal: the judge is never told to say "satisfied".
                    return SimpleNamespace(content=json.dumps({"verdict": "uncertain", "reason": "never met", "missing": []}),
                                           tool_calls=(), finish_reason="stop", usage=usage, provider="s", model="s",
                                           raw_response=None)
                calls = ()
                if tools and Model.n == 0:
                    from tempera.agent.provider import PlannerToolCall
                    calls = (PlannerToolCall("scoped_http_get", {"url": base + "/", "purpose": "read once"}, "c0"),)
                Model.n += 1
                return SimpleNamespace(content="{}", tool_calls=calls, finish_reason="stop", usage=usage, provider="s",
                                       model="s", raw_response=None)

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        config = {"target": {"url": base}, "scope": {"destructive_actions": False},
                  "goal": {"description": "Find a weakness that this harmless target does not have.",
                           "goals": ["a weakness that cannot be observed here is confirmed"]},
                  "policy": {"execution_profile": "read_only_first"},
                  "runtime": {"max_steps": 50, "worker_count": 1, "max_run_seconds": 1, "request_timeout_seconds": 5,
                              "artifact_dir": str(root / "out")},
                  "planner": {"mode": "llm", "provider": "deepseek", "model": "scripted"}}
        path = root / "agent.yaml"
        path.write_text(yaml.safe_dump(config), encoding="utf-8")

        result = run_assessment(path, config, _inspect_loaded(path, config, check_roe_file=False),
                                model_provider=Model())

        self.assertEqual(result["status"], "timeout")
        self.assertEqual(result["termination_reason"], "time_limit")
        self.assertFalse(result["goal_met"])
        self.assertTrue(result["open_goals"], "the unmet goal must stay open, not be silently closed")
        timing = result.get("timing") or {}
        usage = result.get("usage") or {}
        self.assertGreater(timing.get("duration_sec", 0), 0)
        self.assertGreater(usage.get("total_tokens", 0), 0)

        reports = list((root / "out" / "runs").glob("*/report.json"))
        self.assertEqual(len(reports), 1)
        persisted = json.loads(reports[0].read_text(encoding="utf-8"))
        self.assertEqual(persisted["termination_reason"], "time_limit")
        self.assertFalse(persisted["goal_met"])
        self.assertGreater(persisted["timing"]["duration_sec"], 0)
        self.assertGreater(persisted["usage"]["total_tokens"], 0)


if __name__ == "__main__":
    unittest.main()
