"""The real live Run path (agents/strategy/planner.py -> agents/pentest/agent.py ->
tools/worker_dispatch.py) never knew about kali_tool at all before this patch: a different,
unreachable stack (runtime/policy_gate.py, state/agent_state.py) carried that support, so the
Planner never offered kali_tool as a function and the live run never executed one even when
execution_mode was set to "container". These tests pin the minimal wiring added to the stack
that actually runs: planner_tools() offers kali_tool only when scope.allowed_container_ids is
non-empty, parse_kali_tool_intent()/kali_tool_intent() round-trip, and
WorkerToolDispatcher.dispatch("kali_tool", ...) re-checks the container_id and tool_name before
calling the real executor — it never trusts the Planner's own check alone."""
from __future__ import annotations

import unittest
from types import SimpleNamespace


class PlannerToolsOffersKaliToolOnlyWithContainers(unittest.TestCase):
    def test_kali_tool_is_absent_without_allowed_container_ids(self):
        from tempera.agents.strategy.planner import planner_tools

        names = {tool["function"]["name"] for tool in planner_tools(capability_only=False)}
        self.assertNotIn("kali_tool", names)

    def test_kali_tool_is_offered_once_a_container_is_approved(self):
        from tempera.agents.strategy.planner import planner_tools

        tools = planner_tools(capability_only=False, allowed_container_ids=("cve-2023-37999-agent-1",))
        names = {tool["function"]["name"] for tool in tools}
        self.assertIn("kali_tool", names)
        spec = next(tool for tool in tools if tool["function"]["name"] == "kali_tool")
        self.assertIn("nmap", spec["function"]["parameters"]["properties"]["tool_name"]["enum"])


class KaliToolIntentRoundTrip(unittest.TestCase):
    def test_encode_then_parse_recovers_the_same_fields(self):
        from tempera.agents.strategy.planner import kali_tool_intent, parse_kali_tool_intent

        text = kali_tool_intent("curl", "-s http://target:9090/", "cve-2023-37999-agent-1", "probe reachability")
        tool_name, tool_args, container_id, reason = parse_kali_tool_intent(text)
        self.assertEqual((tool_name, tool_args, container_id, reason),
                         ("curl", "-s http://target:9090/", "cve-2023-37999-agent-1", "probe reachability"))

    def test_parse_rejects_a_differently_shaped_intent(self):
        from tempera.agents.strategy.planner import parse_kali_tool_intent

        with self.assertRaises(ValueError):
            parse_kali_tool_intent('{"kind": "http_request", "url": "http://x/"}')


class WorkerDispatchKaliTool(unittest.TestCase):
    @staticmethod
    def _dispatcher(*, allowed_container_ids=("cve-2023-37999-agent-1",), executor=None):
        from tempera.tools.worker_dispatch import WorkerToolDispatcher

        evidence = SimpleNamespace(put_response=lambda _outcome: "evidence-digest")
        boundary = SimpleNamespace(scope=SimpleNamespace(allowed_container_ids=allowed_container_ids))
        store = SimpleNamespace(worker_still_active=lambda *a, **k: True)
        dispatcher = WorkerToolDispatcher(store, boundary, evidence, task_id=1)
        if executor is not None:
            dispatcher._kali_executor = executor
        return dispatcher

    @staticmethod
    def _intent():
        return {"id": 1, "owner": "worker-1", "pause_generation": 0}

    def test_successful_exec_is_recorded_as_observed_evidence(self):
        executor = SimpleNamespace(_execute_authorized=lambda action: SimpleNamespace(
            error=None, response={"stdout": "200", "exit_code": 0},
        ))
        dispatcher = self._dispatcher(executor=executor)
        result = dispatcher.dispatch(
            "kali_tool", self._intent(), kali_tool_name="curl", kali_tool_args="-s http://target:9090/",
            container_id="cve-2023-37999-agent-1", purpose="probe reachability",
        )
        self.assertEqual(result.tool, "kali_tool")
        self.assertEqual(result.status, "observed")
        self.assertEqual(result.outcome, "success")
        self.assertEqual(result.evidence_sha256, "evidence-digest")
        self.assertEqual(result.artifact["tool_name"], "curl")
        self.assertEqual(result.artifact["exit_code"], 0)

    def test_executor_error_is_reported_not_silently_dropped(self):
        executor = SimpleNamespace(_execute_authorized=lambda action: SimpleNamespace(
            error="60초 안에 끝나지 않았습니다", response={"stdout": "", "exit_code": None},
        ))
        dispatcher = self._dispatcher(executor=executor)
        result = dispatcher.dispatch(
            "kali_tool", self._intent(), kali_tool_name="nmap", kali_tool_args="-p 80 target",
            container_id="cve-2023-37999-agent-1", purpose="port scan",
        )
        self.assertEqual(result.status, "transport_failed")
        self.assertEqual(result.outcome, "execution_error")
        self.assertIn("60초", result.detail)

    def test_a_container_id_outside_scope_is_refused_before_any_exec(self):
        from tempera.tools.worker_dispatch import WorkerToolDispatchError

        called = []
        executor = SimpleNamespace(_execute_authorized=lambda action: called.append(action) or SimpleNamespace(
            error=None, response={"stdout": "", "exit_code": 0},
        ))
        dispatcher = self._dispatcher(allowed_container_ids=("cve-2023-37999-agent-1",), executor=executor)
        with self.assertRaises(WorkerToolDispatchError):
            dispatcher.dispatch(
                "kali_tool", self._intent(), kali_tool_name="curl", kali_tool_args="",
                container_id="some-other-container", purpose="x",
            )
        self.assertEqual(called, [])

    def test_a_tool_outside_the_allowlist_is_refused_before_any_exec(self):
        from tempera.tools.worker_dispatch import WorkerToolDispatchError

        called = []
        executor = SimpleNamespace(_execute_authorized=lambda action: called.append(action) or SimpleNamespace(
            error=None, response={"stdout": "", "exit_code": 0},
        ))
        dispatcher = self._dispatcher(executor=executor)
        with self.assertRaises(WorkerToolDispatchError):
            dispatcher.dispatch(
                "kali_tool", self._intent(), kali_tool_name="rm", kali_tool_args="-rf /",
                container_id="cve-2023-37999-agent-1", purpose="x",
            )
        self.assertEqual(called, [])


if __name__ == "__main__":
    unittest.main()
