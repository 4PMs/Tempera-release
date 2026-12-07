import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

EXTENSIONS = Path(__file__).resolve().parents[2] / "apps" / "console" / "frontend" / "extensions"
NODE = shutil.which("node")

# Loads an extension the way a browser would (plain script) with just enough stubs for its top level to run.
HARNESS = """
const fs = require("fs"), vm = require("vm");
const [file, expression] = process.argv.slice(2);
const sandbox = {
  module: { exports: {} }, console,
  document: { querySelector: () => null, querySelectorAll: () => [], body: {}, documentElement: { dataset: {} } },
  window: { setTimeout: () => 0, addEventListener: () => {} },
  setTimeout: () => 0, setInterval: () => 0, requestAnimationFrame: () => 0,
  MutationObserver: class { observe() {} }, fetch: async () => ({ ok: false }),
  Date, Math, Number, String, Array, Map, Object, JSON, NodeFilter: {},
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(file, "utf8"), sandbox);
const api = sandbox.module.exports;
console.log(JSON.stringify(vm.runInNewContext(expression, { api })));
"""


def evaluate(extension: str, expression: str):
    with tempfile.TemporaryDirectory() as directory:
        harness = Path(directory) / "harness.js"
        harness.write_text(HARNESS, encoding="utf-8")
        result = subprocess.run([NODE, str(harness), str(EXTENSIONS / extension), expression],
                                capture_output=True, text=True, encoding="utf-8", timeout=30)
    if result.returncode:
        raise AssertionError(result.stderr)
    return json.loads(result.stdout)


@unittest.skipUnless(NODE, "node is not installed")
class TokenUsageTrend(unittest.TestCase):
    def test_average_covers_measured_runs_only(self):
        runs = json.dumps([{"tokens_total": 100}, {"tokens_total": 300}, {"tokens_total": None}, {}])
        summary = evaluate("token-usage-trend.js", f"api.tokenSummary({runs})")
        self.assertEqual((len(summary["tokenRuns"]), summary["average"]), (2, 200))

    def test_nothing_measured_is_no_average_not_zero(self):
        for runs in ("[]", "[{tokens_total: null}]", "[{tokens_total: ''}]", "[{tokens_total: 0}]"):
            with self.subTest(runs):
                self.assertIsNone(evaluate("token-usage-trend.js", f"api.tokenSummary({runs}).average"))


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(NODE, "node is not installed")
class RunOrchestrationExtension(unittest.TestCase):
    def test_renders_only_stored_values_and_escapes_them(self):
        view = {"available": True, "worker_count": 2, "workers": [{"worker": "w#1", "current_intent": None, "intents": ["a"], "observations": 1}],
                "intents": [{"intent_id": "<b>a</b>", "worker": "w#1", "state": "blocked", "status_reason": "completion_conditions_not_met",
                             "depends_on": [], "waiting_on": [], "started_at": "2026-12-01T00:00:00.000+00:00",
                             "ended_at": "2026-12-01T00:00:01.000+00:00", "observation_ids": ["o1"],
                             "completion": {"complete": False, "reason": "completion_conditions_not_met", "trust": "none", "unmet": ["x"]}}],
                "termination": {"reason": "no_executable_intent", "goal_met": False},
                "model_usage": {"by_agent": {"planner": {"total_tokens": 12}}, "per_worker_note": "n"}, "finding_verification": None}
        html = evaluate("run-orchestration.js", "api.render(" + json.dumps(view) + ")")
        self.assertIn("완료 거부/차단", html)
        self.assertIn("completion_conditions_not_met".replace("completion_conditions_not_met", "완료 조건 미충족"), html)
        self.assertIn("실행 가능한 작업 없음(목표 미완료)", html)
        self.assertNotIn("<b>a</b>", html)
        self.assertIn("&lt;b&gt;a&lt;/b&gt;", html)
        self.assertIn("planner 12", html)
