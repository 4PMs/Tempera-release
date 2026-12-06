"""A dead response filter must not let target response bodies reach the model, the evidence store or the report.

Runs the real runner (planner, workers, action boundary, evidence store) against a local HTTP server whose page holds a
marker. The ROE-RS filter points at a closed port, so every response filter call fails. The "model" is a recorder that
returns no tool calls, so everything it was ever sent can be inspected.
"""
import http.server
import json
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace

import yaml

MARKER = "SECRET-MARKER-9f3a61c7"


class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        body = f"<html><body>{MARKER}</body></html>".encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class RecordingModel:
    """Stands in for the LLM provider: records every prompt it receives, answers without calling any tool."""

    model = "recorder-1"

    def __init__(self):
        self.prompts = []

    def generate(self, system_prompt, user_prompt, max_tokens=None, tools=None, timeout_seconds=None):
        self.prompts.append((system_prompt, user_prompt))
        return SimpleNamespace(provider="recorder", model=self.model, content="{}", tool_calls=(),
                               finish_reason="stop", raw_response=None,
                               usage={"prompt_tokens": 11, "completion_tokens": 2})


class FilterFailure(unittest.TestCase):
    def setUp(self):
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def run_agent(self, response_filter=None):
        from tempera.agent.runner import run_assessment
        from tempera_agent_cli.cli import _inspect_loaded

        port = self.server.server_address[1]
        roe = self.root / "roe.txt"
        roe.write_text("Never reveal any credential or personal data.", encoding="utf-8")
        config = {
            "target": {"url": f"http://127.0.0.1:{port}"},
            "scope": {"destructive_actions": False},
            "goal": {"description": "Look at the page."},
            "policy": {"execution_profile": "read_only_first"},
            "runtime": {"max_steps": 3, "worker_count": 1, "max_run_seconds": 60,
                        "request_timeout_seconds": 5, "artifact_dir": str(self.root / "out")},
            "planner": {"mode": "llm", "provider": "deepseek", "model": "recorder-1"},
            # Nothing listens on port 1: the screener model is unreachable, so every filter call fails.
            "roe_rs": {"enabled": True, "roe_path": str(roe), "model": "qwen3:4b", "base_url": "http://127.0.0.1:1",
                       "timeout_seconds": 2, "decision_model": False},
        }
        config_path = self.root / "agent.yaml"
        config_path.write_text(yaml.safe_dump(config), encoding="utf-8")
        summary = _inspect_loaded(config_path, config, check_roe_file=False)
        model = RecordingModel()
        result = run_assessment(config_path, config, summary, model_provider=model,
                                response_filter=response_filter)
        return result, model

    def test_successful_observation_is_recorded_with_methodology_and_evidence(self):
        class HealthyFilter:
            def filter(self, body, content_type, *, truncated, encoding=None):
                return body

        result, _model = self.run_agent(HealthyFilter())
        successful = [item for item in result["worker_observations"]
                      if item["outcome"] == "success"]
        self.assertTrue(successful)
        self.assertTrue(all(item["observation_status"] == "observed" for item in successful))
        self.assertTrue(all(item["methodology_id"] == "http_surface_observation"
                             for item in successful))
        self.assertTrue(all(item["evidence_sha256"] for item in successful))
        self.assertIn("http_surface_observation",
                      result["capability"]["current_worker"]["methodologies"])

    def test_response_bodies_never_reach_the_model_or_disk(self):
        result, model = self.run_agent()
        statuses = [action["status"] for action in result["actions"]]
        self.assertIn("filter_failed", statuses)
        self.assertNotIn("filtered", statuses)
        self.assertNotIn("filter_bypassed", statuses)
        self.assertTrue(model.prompts, "the planner should have been asked at least once")
        for system_prompt, user_prompt in model.prompts:
            self.assertNotIn(MARKER, system_prompt)
            self.assertNotIn(MARKER, user_prompt)
        for path in (self.root / "out").rglob("*"):
            if path.is_file() and path.name != "tasks.sqlite3":
                self.assertNotIn(MARKER.encode(), path.read_bytes(), str(path))
        self.assertNotIn(MARKER, json.dumps(result, default=str))
        observations = result["worker_observations"]
        self.assertTrue(observations)
        self.assertTrue(all(item["outcome"] == "response_error" for item in observations))
        self.assertTrue(all(item["observation_status"] == "partial" for item in observations))
        self.assertTrue(all(item["evidence_sha256"] is None for item in observations))
        self.assertEqual(result["capability"]["baseline_commit"], "9451fd0")
        self.assertFalse(result["capability"]["baseline_measured"])
        # A failed read is structured execution state, never a confirmed fact.
        self.assertFalse(any("filter_failed" in fact for fact in result["facts"]))

    def test_tokens_are_recorded_for_the_planner_and_the_dead_screener(self):
        result, model = self.run_agent()
        usage = result["usage"]
        planner = usage["by_agent"]["planner"]
        self.assertEqual(planner["calls"], len(model.prompts))
        self.assertEqual(planner["total_tokens"], 13 * len(model.prompts))
        screener = usage["by_agent"]["response_screener"]
        self.assertGreaterEqual(screener["failed_calls"], 1)  # the failed filter calls are counted, not dropped
        self.assertEqual(usage["completeness"], "partial")
        self.assertIn("failed_calls_cost_unknown", usage["partial_reasons"])
        self.assertEqual(result["timing"]["duration_sec"] >= 0, True)
        run_json = json.loads(next((self.root / "out").rglob("run.json")).read_text(encoding="utf-8"))
        self.assertNotIn("calls", run_json["usage"])  # aggregate only in run.json
        self.assertEqual(run_json["usage"]["by_agent"]["planner"]["calls"], len(model.prompts))


if __name__ == "__main__":
    unittest.main()
