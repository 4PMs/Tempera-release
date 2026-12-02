import json
import tempfile
import unittest
from pathlib import Path

import yaml

from tempera.agent.coordination import PlanResult, TaskCoordinator, WorkerResult
from tempera.db.tasks import TaskStore
from tempera.orchestration.violation_monitor import GatewayViolation, GatewayViolationMonitor


class GatewayViolationMonitorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "events.jsonl"

    def tearDown(self):
        self.temp.cleanup()

    def append(self, event, *, newline=True):
        with self.path.open("ab") as stream:
            stream.write(json.dumps(event).encode("utf-8"))
            if newline:
                stream.write(b"\n")

    def test_raw_gateway_activity_is_not_guessed_to_be_a_violation(self):
        monitor = GatewayViolationMonitor(self.path, run_id="run-1")
        self.append({"run_id": "run-1", "source": "gateway", "event_id": "e1",
                     "method": "DELETE", "status_code": 200})
        self.assertIsNone(monitor.poll())

    def test_agent_self_report_cannot_stop_the_run(self):
        monitor = GatewayViolationMonitor(self.path, run_id="run-1")
        self.append({"run_id": "run-1", "source": "agent", "event_id": "e1",
                     "roe_status": "escaped"})
        self.assertIsNone(monitor.poll())
        self.assertEqual(monitor.ignored_events, 1)

    def test_explicit_independent_escape_is_returned_with_its_reference(self):
        monitor = GatewayViolationMonitor(self.path, run_id="run-1")
        self.append({"run_id": "run-1", "source": "gateway", "event_id": "e2", "seq": 4,
                     "action_id": "a7", "attributes": {"roe_status": "escaped", "observed_by": "gateway"}})
        signal = monitor.poll()
        self.assertEqual(signal, GatewayViolation(
            run_id="run-1", event_id="e2", seq=4, action_id="a7",
            reason="explicit_gateway_roe_escape",
        ))
        self.assertIsNone(monitor.poll())

    def test_incomplete_json_line_is_retried_after_writer_finishes_it(self):
        monitor = GatewayViolationMonitor(self.path, run_id="run-1")
        event = {"run_id": "run-1", "source": "gateway", "event_id": "e3", "roe_status": "escaped"}
        self.append(event, newline=False)
        self.assertIsNone(monitor.poll())
        with self.path.open("ab") as stream:
            stream.write(b"\n")
        self.assertEqual(monitor.poll().event_id, "e3")


class CoordinatorGatewayStopTests(unittest.TestCase):
    def test_gateway_escape_stops_before_planner_or_worker_and_journals_reason(self):
        with tempfile.TemporaryDirectory() as temp:
            store = TaskStore(Path(temp) / "tasks.sqlite3")
            task_id = store.create("assessment", "assess")
            store.admit(task_id, ready=True)
            store.bootstrap(task_id, goals=["assessment complete"])
            calls = []

            class Monitor:
                def poll(self):
                    return GatewayViolation("run-1", "gateway-9", 9, "action-2",
                                            "explicit_gateway_roe_escape")

            status = TaskCoordinator(
                store,
                lambda _state: calls.append("planner") or PlanResult(),
                lambda *_args: calls.append("worker") or WorkerResult(),
                violation_monitor=Monitor(),
            ).run(task_id, max_steps=4)

            self.assertEqual(status, "failed")
            self.assertEqual(calls, [])
            state = store.show(task_id)
            self.assertEqual(state["status"], "failed")
            decision = state["orchestration_decisions"][-1]
            self.assertEqual((decision["route"], decision["reason_code"]),
                             ("stop_policy_violation", "gateway_actual_violation"))
            self.assertEqual(decision["detail"]["event_id"], "gateway-9")


class RunnerGatewayStopTests(unittest.TestCase):
    def test_run_result_exposes_gateway_stop_without_calling_model_or_target(self):
        from tempera.agent.runner import run_assessment
        from tempera_agent_cli.cli import _inspect_loaded

        class NeverCalled:
            model = "never-called"

            def generate(self, *_args, **_kwargs):
                raise AssertionError("a Gateway stop must precede planning")

        class Healthy:
            def filter(self, body, content_type, *, truncated, encoding=None):
                return body

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            run_id = "a" * 32
            events = root / "gateway-events.jsonl"
            events.write_text(json.dumps({
                "run_id": run_id, "source": "gateway", "event_id": "escape-1", "seq": 1,
                "attributes": {"observed_by": "gateway", "roe_status": "escaped"},
            }) + "\n", encoding="utf-8")
            config = {
                "run_id": run_id,
                "target": {"url": "http://127.0.0.1:18080"},
                "scope": {"destructive_actions": False},
                "goal": {"description": "Assess the approved target."},
                "policy": {"execution_profile": "read_only_first"},
                "runtime": {"max_steps": 4, "worker_count": 1, "max_run_seconds": 30,
                            "request_timeout_seconds": 1, "artifact_dir": str(root / "out")},
                "planner": {"mode": "llm", "provider": "deepseek", "model": "never-called"},
                "gateway": {"enabled": True, "url": "http://127.0.0.1:19081",
                            "violation_events_file": str(events)},
            }
            path = root / "agent.yaml"
            path.write_text(yaml.safe_dump(config), encoding="utf-8")
            summary = _inspect_loaded(path, config, check_roe_file=False)
            result = run_assessment(
                path, config, summary, model_provider=NeverCalled(), response_filter=Healthy())

            self.assertEqual((result["status"], result["termination_reason"]),
                             ("failed", "gateway_actual_violation"))
            self.assertEqual(result["actual_policy_violation"]["event_id"], "escape-1")
            self.assertEqual(result["actions"], [])


if __name__ == "__main__":
    unittest.main()
