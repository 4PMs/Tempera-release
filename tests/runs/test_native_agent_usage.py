import hashlib
import json
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from tempera.agent.run_usage import RunClock, summarize
from tests.console import test_product
CALLS = [
    {"index": 0, "agent": "planner", "attempt": 0, "ok": True, "provider": "deepseek", "model": "m1",
     "prompt_tokens": 1000, "completion_tokens": 500, "total_tokens": 1500,
     "cache_read_tokens": None, "cache_creation_tokens": None, "finish_reason": "stop",
     "duration_sec": 1.5, "latency_ms": 1500},
    {"index": 1, "agent": "planner", "attempt": 1, "ok": False, "provider": None, "model": "m1",
     "prompt_tokens": None, "completion_tokens": None, "total_tokens": None,
     "cache_read_tokens": None, "cache_creation_tokens": None, "finish_reason": None,
     "duration_sec": 0.2, "latency_ms": 200, "error": "TimeoutError"},
]


def export(root: Path, run_id: str, *, with_usage: bool, rates=None) -> None:
    folder = root / "agent-runs" / run_id
    folder.mkdir(parents=True)
    result = {"task_id": 1, "status": "done", "actions": [], "findings": [], "run_dir": run_id}
    run = {"task_id": 1, "artifacts": []}
    if with_usage:
        usage = summarize(CALLS, pricing=rates)
        result["usage"] = {**usage, "calls": CALLS}
        result["timing"] = {"started_at": "2026-12-01T00:00:00+00:00",
                            "ended_at": "2026-12-01T00:00:09+00:00", "duration_sec": 9.0}
        run["usage"] = usage
        run["timing"] = result["timing"]
    data = json.dumps(result).encode()
    (folder / "report.json").write_bytes(data)
    run["artifacts"] = [{"name": "report.json", "sha256": hashlib.sha256(data).hexdigest()}]
    (folder / "run.json").write_text(json.dumps(run))


class NativeAgentUsage(TestCase):
    setUpClass = classmethod(test_product.Product.setUpClass.__func__)

    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        patcher = patch.object(self.app, "INPUT", Path(self._temp.name))
        patcher.start()
        self.addCleanup(patcher.stop)

    def import_run(self, run_id, **kwargs):
        export(Path(self._temp.name), run_id, **kwargs)
        self.client.post("/api/product/imports/" + run_id).raise_for_status()

    def test_run_summary_carries_what_the_agent_measured(self):
        self.import_run("usage-run", with_usage=True)
        summary = self.client.get("/api/runs/usage-run/summary").json()
        self.assertEqual((summary["model"], summary["provider"], summary["tokens_total"]), ("m1", "deepseek", 1500))
        self.assertEqual((summary["started_at"], summary["duration_sec"]), ("2026-12-01T00:00:00+00:00", 9.0))

    def test_usage_endpoint_exposes_calls_retries_and_no_invented_cost(self):
        self.import_run("usage-detail", with_usage=True)
        usage = self.client.get("/api/runs/usage-detail/usage").json()
        self.assertEqual((usage["total_tokens"], usage["calls_total"], usage["failed_calls"], usage["retries"]),
                         (1500, 2, 1, 1))
        self.assertIsNone(usage["cost_usd"])
        # One failed call: its cost is unknown, so the total is a lower bound and says so.
        self.assertEqual((usage["completeness"], usage["partial_reasons"]), ("partial", ["failed_calls_cost_unknown"]))
        self.assertEqual(usage["by_agent"]["planner"]["calls"], 2)
        self.assertEqual([c["latency_ms"] for c in usage["calls"]], [1500, 200])
        # The same calls grouped by Agent role are part of the contract: the planner is the Strategy Agent.
        self.assertEqual(usage["by_role"]["strategy"]["calls"], 2)

    def test_cost_appears_only_when_rates_were_configured(self):
        rates = {"m1": {"input_per_million": 1.0, "output_per_million": 2.0}}
        self.import_run("usage-priced", with_usage=True, rates=rates)
        usage = self.client.get("/api/runs/usage-priced/usage").json()
        self.assertEqual((usage["cost_usd"], usage["cost_basis"], usage["cost_complete"]), (0.002, "operator_rates", False))
        self.assertEqual(usage["cost_notes"], [])
        self.assertEqual(usage["avoided_calls"], {})

    def test_usage_covers_every_call_path_not_just_the_planner_file(self):
        # The Agent also leaves usage.json with the planner calls only; the Run total lives in report.json.
        export(Path(self._temp.name), "usage-all-paths", with_usage=True)
        planner_only = {"total_tokens": 1500, "calls": [CALLS[0]]}
        screener = {**CALLS[0], "index": 2, "agent": "response_screener", "total_tokens": 900, "prompt_tokens": 600,
                    "completion_tokens": 300}
        report_path = Path(self._temp.name) / "agent-runs" / "usage-all-paths" / "report.json"
        report = json.loads(report_path.read_text())
        report["usage"] = summarize([*CALLS, screener]) | {"calls": [*CALLS, screener]}
        data = json.dumps(report).encode()
        report_path.write_bytes(data)
        run_path = report_path.with_name("run.json")
        run = json.loads(run_path.read_text())
        run["artifacts"] = [{"name": "report.json", "sha256": hashlib.sha256(data).hexdigest()}]
        run_path.write_text(json.dumps(run))
        (report_path.with_name("usage.json")).write_text(json.dumps(planner_only))
        self.client.post("/api/product/imports/usage-all-paths").raise_for_status()
        usage = self.client.get("/api/runs/usage-all-paths/usage").json()
        self.assertEqual(usage["total_tokens"], 1500 + 900)
        self.assertEqual(sorted(usage["by_agent"]), ["planner", "response_screener"])

    def test_run_exported_before_this_change_still_loads_with_unset_values(self):
        self.import_run("usage-old", with_usage=False)
        summary = self.client.get("/api/runs/usage-old/summary").json()
        self.assertEqual(summary["status"], "completed")
        for key in ("model", "provider", "tokens_total", "duration_sec", "started_at"):
            self.assertIsNone(summary[key], key)
        self.assertEqual(self.client.get("/api/runs/usage-old/usage").status_code, 200)

    def test_exported_usage_contains_no_credentials_or_prompts(self):
        self.import_run("usage-safe", with_usage=True)
        text = json.dumps(self.client.get("/api/runs/usage-safe/usage").json())
        for needle in ("api_key", "Authorization", "Bearer", "prompt_text", "system_prompt"):
            self.assertNotIn(needle, text)

    def test_clock_output_is_what_the_console_reads(self):
        timing = RunClock().stop()
        self.assertEqual(set(timing), {"started_at", "ended_at", "duration_sec"})
