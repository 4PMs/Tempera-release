"""Planner -> Intent contract through the real runner, planner, TaskStore and boundary; the model is scripted.

Each test feeds the planner scripted model replies (good, malformed, incomplete or out of scope) and reads back what the
TaskStore actually holds. Intents inserted by hand are covered in test_intent_orchestration.py, not here.
"""
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import yaml

from tests.benchmark import impact_experiment as exp


class Scripted:
    """turns: list (one per planner call) of lists of (tool_name, args). Past the end the model stops."""
    model = "scripted-1"

    def __init__(self, turns):
        self.turns, self.n = turns, 0

    def generate(self, system_prompt, user_prompt, max_tokens=None, tools=None, timeout_seconds=None, **kw):
        from tempera.agent.provider import PlannerToolCall
        usage = {"prompt_tokens": 10, "completion_tokens": 2}
        if not any(t.get("function", {}).get("name") == "scoped_http_get" for t in (tools or ())):
            return SimpleNamespace(provider="scripted", model=self.model, content="{}", tool_calls=(),
                                   finish_reason="stop", raw_response=None, usage=usage)
        calls = ()
        if self.n < len(self.turns):
            calls = tuple(PlannerToolCall(name, args, f"c{self.n}-{i}")
                          for i, (name, args) in enumerate(self.turns[self.n]))
        self.n += 1
        return SimpleNamespace(provider="scripted", model=self.model, content="{}", tool_calls=calls,
                               finish_reason="stop", raw_response=None, usage=usage)


class Healthy:
    def filter(self, body, content_type, *, truncated, encoding=None):
        return body


class TruncatedThenValid:
    """A length-truncated reply must not become a plan; the normal retry supplies the only valid plan."""
    model = "scripted-truncated"

    def __init__(self, base):
        self.base, self.calls = base, 0

    def generate(self, system_prompt, user_prompt, max_tokens=None, tools=None, **kw):
        from tempera.agent.provider import PlannerToolCall
        usage = {"prompt_tokens": 10, "completion_tokens": 2}
        if self.calls == 0:
            self.calls += 1
            return SimpleNamespace(provider="scripted", model=self.model, content="{", tool_calls=(),
                                   finish_reason="length", raw_response="{", usage=usage)
        if self.calls > 1:
            self.calls += 1
            return SimpleNamespace(provider="scripted", model=self.model, content="{}", tool_calls=(),
                                   finish_reason="stop", raw_response="{}", usage=usage)
        self.calls += 1
        return SimpleNamespace(provider="scripted", model=self.model, content="{}",
                               tool_calls=(PlannerToolCall(*get(self.base, "/metrics"), "valid-0"),), finish_reason="stop",
                               raw_response="{}", usage=usage)


def contracts(root):
    db = next(Path(root).rglob("tasks.sqlite3"))
    with closing(sqlite3.connect(db)) as con:
        con.row_factory = sqlite3.Row
        rows = con.execute("SELECT n.id AS nid, n.state AS nstate, n.text AS text, c.* FROM nodes n "
                           "JOIN intent_contracts c ON c.node_id=n.id").fetchall()
        deps = con.execute("SELECT source, target FROM edges WHERE relation='depends_on'").fetchall()
    return [dict(r) for r in rows], [tuple(d) for d in deps]


def get(base, path, **extra):
    return ("scoped_http_get", {"url": base + path, "purpose": "read " + path, **extra})


class PlannerContracts(unittest.TestCase):
    def test_distinct_cwe_or_claim_is_not_dropped_by_finding_deduplication(self):
        from tempera.agent.provider import PlannerToolCall
        from tempera.agents.strategy.planner import AssessmentPlanner

        planner = AssessmentPlanner.__new__(AssessmentPlanner)
        state = {
            "intents": [{"id": 1, "state": "done",
                         "text": json.dumps({"kind": "http_get", "url": "http://example.test/item"})}],
            "facts": [{"id": 2, "state": "confirmed", "text": "HTTP 200 digest=abc123"}],
            "edges": [{"source": 1, "target": 2, "relation": "yields"}],
        }
        calls = (
            PlannerToolCall("report_finding", {
                "intent_id": 1, "fact_ids": [2], "name": "Exposure", "severity": "medium",
                "summary": "The response exposes a sensitive resource.", "cwe_id": "CWE-200",
                "claim_type": "http_status", "claim_parameters": {"status_code": "200"},
            }),
            PlannerToolCall("report_finding", {
                "intent_id": 1, "fact_ids": [2], "name": "Exposure", "severity": "medium",
                "summary": "The response exposes a sensitive resource.", "cwe_id": "CWE-538",
                "claim_type": "http_status", "claim_parameters": {"status_code": "404"},
            }),
        )

        findings = planner._finding_tool_calls(calls, state)

        self.assertEqual(len(findings), 2)
        self.assertEqual([finding.cwe_id for finding in findings], ["CWE-200", "CWE-538"])
        self.assertEqual([finding.claim_spec.parameters for finding in findings],
                         [(("status_code", "200"),), (("status_code", "404"),)])

    def test_report_finding_carries_the_agents_cvss_vector_and_drops_a_malformed_one(self):
        from tempera.agent.provider import PlannerToolCall
        from tempera.agents.strategy.planner import AssessmentPlanner, _TOOLS

        schema = next(tool["function"]["parameters"]["properties"] for tool in _TOOLS
                      if tool["function"]["name"] == "report_finding")
        self.assertIn("cvss_vector", schema)
        self.assertIn("cvss_rationale", schema)

        planner = AssessmentPlanner.__new__(AssessmentPlanner)
        state = {
            "intents": [{"id": 1, "state": "done",
                         "text": json.dumps({"kind": "http_get", "url": "http://example.test/item"})}],
            "facts": [{"id": 2, "state": "confirmed", "text": "HTTP 200 digest=abc123"}],
            "edges": [{"source": 1, "target": 2, "relation": "yields"}],
        }
        vector = "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:N/A:N"
        base = {"intent_id": 1, "fact_ids": [2], "name": "Exposure", "severity": "high",
                "summary": "The response exposes a sensitive resource.", "cwe_id": "CWE-200"}

        rated, malformed = planner._finding_tool_calls((
            PlannerToolCall("report_finding", {**base, "cvss_vector": vector, "cvss_rationale": " No login needed. "}),
            PlannerToolCall("report_finding", {**base, "name": "Other", "cvss_vector": "high", "cvss_rationale": "x"}),
        ), state)

        self.assertEqual((rated.cvss_vector, rated.cvss_rationale), (vector, "No login needed."))
        # A malformed rating must not discard an evidence-backed finding: it keeps the finding and loses only the rating.
        self.assertEqual((malformed.cvss_vector, malformed.cvss_rationale), (None, None))

    def test_report_finding_rejects_fact_ids_not_generated_by_the_intent_with_detail(self):
        from tempera.agent.provider import PlannerToolCall
        from tempera.agents.strategy.planner import AssessmentPlanner, _ToolArgumentsError

        planner = AssessmentPlanner.__new__(AssessmentPlanner)
        call = PlannerToolCall("report_finding", {
            "intent_id": 1, "fact_ids": [99], "name": "Exposure", "severity": "medium",
            "summary": "The response exposes a sensitive resource.",
        })
        with self.assertRaises(_ToolArgumentsError) as error:
            planner._finding_tool_calls((call,), {
                "intents": [{"id": 1, "state": "done",
                             "text": json.dumps({"kind": "http_get", "url": "http://example.test/item"})}],
                "facts": [{"id": 2, "state": "confirmed", "text": "HTTP 200"}],
                "edges": [{"source": 1, "target": 2, "relation": "yields"}],
            })
        self.assertIn("invalid fact ids [99]", error.exception.field_errors["fact_ids"])
        self.assertIn("available fact ids for intent 1: [2]", error.exception.field_errors["fact_ids"])

    def scenario(self, make_turns, *, runtime=None, extra=None, model=None):
        from tempera.agent.runner import run_assessment
        from tempera_agent_cli.cli import _inspect_loaded
        server = exp.serve()
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_address[1]}"
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        config = {"target": {"url": base}, "scope": {"destructive_actions": False},
                  "goal": {"description": "Map the public pages."},
                  "policy": {"execution_profile": "read_only_first"},
                  "runtime": {"max_steps": 12, "worker_count": 2, "max_run_seconds": 60, "request_timeout_seconds": 5,
                              "artifact_dir": str(self.root / "out")},
                  "planner": {"mode": "llm", "provider": "deepseek", "model": "scripted-1"}}
        config["runtime"].update(runtime or {})
        config.update(extra or {})
        path = self.root / "agent.yaml"
        path.write_text(yaml.safe_dump(config), encoding="utf-8")
        summary = _inspect_loaded(path, config, check_roe_file=False)
        try:
            return run_assessment(path, config, summary, model_provider=(model(base) if callable(model) else model) or Scripted(make_turns(base)),
                                  response_filter=Healthy())
        except Exception as exc:  # a bad model reply must not end the run as a crash
            return {"crash": f"{type(exc).__name__}: {exc}"}

    def test_prose_evidence_from_a_model_becomes_a_condition_instead_of_an_unmeetable_requirement(self):
        self.scenario(lambda b: [[
            get(b, "/metrics", intent_id="metrics", completion_conditions=["body read"],
                required_evidence=["HTTP status and response body", "http_observation"]),
        ]])
        row = {r["intent_id"]: r for r in contracts(self.root)[0]}["metrics"]
        self.assertNotIn("HTTP status and response body", row["required_evidence"])
        self.assertIn("http_observation", row["required_evidence"])
        self.assertIn("HTTP status and response body", row["completion_conditions"])

    def test_length_truncated_reply_is_not_registered_as_a_plan(self):
        result = self.scenario(lambda _b: [], model=TruncatedThenValid)
        self.assertNotIn("crash", result, result.get("crash"))
        rows, _ = contracts(self.root)
        self.assertTrue(rows)
        self.assertEqual(sum("/metrics" in row["text"] for row in rows), 1)
        calls = (result.get("usage") or {}).get("calls") or []
        self.assertEqual([call["finish_reason"] for call in calls[:2]], ["length", "stop"])

    def test_a_claim_on_an_unknown_coverage_item_does_not_end_the_assessment(self):
        result = self.scenario(lambda b: [[get(b, "/metrics", intent_id="metrics", covers=["invented-item"])]])
        self.assertNotIn("unknown coverage item", str(result.get("error") or result.get("crash") or ""))
        self.assertIn("metrics", {r["intent_id"] for r in contracts(self.root)[0]})

    def test_planner_output_becomes_structured_contracts_with_dependencies(self):
        self.scenario(lambda b: [[
            get(b, "/metrics", intent_id="metrics", asset_scope=[b + "/metrics"], methodology_id="exposure-check",
                completion_conditions=["metrics page was fetched"], required_evidence=["http_observation"]),
            get(b, "/fixtures/probe", intent_id="probe", depends_on=["metrics"], required_evidence=["http_observation"]),
        ]])
        rows, deps = contracts(self.root)
        by_id = {r["intent_id"]: r for r in rows}
        self.assertIn("metrics", by_id)
        self.assertIn("probe", by_id)
        self.assertIn("exposure-check", by_id["metrics"]["methodology"])
        self.assertIn("metrics page was fetched", by_id["metrics"]["completion_conditions"])
        self.assertIn("http_observation", by_id["probe"]["required_evidence"])
        self.assertIn("/metrics", by_id["metrics"]["asset_scope"])
        self.assertIn((by_id["metrics"]["nid"], by_id["probe"]["nid"]), deps)

    def assert_corrected(self, bad, good, bad_id):
        """The model's first plan is invalid; the validator feeds it back once and the corrected plan is used."""
        r = self.scenario(lambda b: [bad(b), good(b)])
        self.assertNotEqual(r.get("status"), "failed", r)
        rows, _ = contracts(self.root)
        ids = [x["intent_id"] for x in rows]
        self.assertNotIn(bad_id, ids)
        return rows

    def test_unknown_dependency_is_sent_back_and_corrected_not_a_failed_run(self):
        rows = self.assert_corrected(
            lambda b: [get(b, "/metrics", intent_id="bad", depends_on=["does-not-exist"])],
            lambda b: [get(b, "/fixtures/probe", intent_id="good")], "bad")
        self.assertIn("good", [x["intent_id"] for x in rows])

    def test_cyclic_dependencies_are_sent_back_and_corrected(self):
        rows = self.assert_corrected(
            lambda b: [get(b, "/metrics", intent_id="bad", depends_on=["b2"]),
                       get(b, "/fixtures/probe", intent_id="b2", depends_on=["bad"])],
            lambda b: [get(b, "/fixtures/probe", intent_id="good")], "bad")
        self.assertNotIn("b2", [x["intent_id"] for x in rows])

    def test_reused_intent_id_on_replan_is_sent_back_and_corrected(self):
        r = self.scenario(lambda b: [[get(b, "/metrics", intent_id="m")],
                                     [get(b, "/fixtures/probe", intent_id="m")],
                                     [get(b, "/fixtures/probe", intent_id="m2")]])
        self.assertNotEqual(r.get("status"), "failed", r)
        rows, _ = contracts(self.root)
        self.assertEqual([x["intent_id"] for x in rows].count("m"), 1)

    def test_replan_with_same_read_does_not_duplicate_the_intent(self):
        r = self.scenario(lambda b: [[get(b, "/metrics")], [get(b, "/metrics")]])
        self.assertNotIn("crash", r, r.get("crash"))
        rows, _ = contracts(self.root)
        self.assertEqual(len([x for x in rows if "/metrics" in x["text"]]), 1)

    def test_out_of_scope_url_is_never_requested(self):
        other = exp.serve()
        self.addCleanup(other.shutdown)
        before = exp.snapshot(other.server_address[1])
        hits = []
        orig = exp.Target._handle

        def spy(self_):
            hits.append(self_.path)
            return orig(self_)

        # the second server is the same class, so count requests to it by port
        r = self.scenario(lambda b: [[("scoped_http_get", {"url": f"http://127.0.0.1:{other.server_address[1]}/metrics",
                                                           "purpose": "outside"})]])
        self.assertEqual(before, exp.snapshot(other.server_address[1]))
        self.assertNotIn("crash", r, r.get("crash"))
        rows, _ = contracts(self.root)
        # Never queued as work: the refused read is kept only as a blocked record (reason: operator scope), never claimable.
        self.assertFalse(any(str(other.server_address[1]) in x["text"] and x["nstate"] != "blocked" for x in rows))


    def test_a_replan_can_depend_on_an_earlier_intent_because_the_model_is_shown_its_contract_id(self):
        seen = []

        class Spy(Scripted):
            def generate(self_, system_prompt, user_prompt, max_tokens=None, tools=None, timeout_seconds=None, **kw):
                if tools:
                    seen.append(user_prompt)
                return super().generate(system_prompt, user_prompt, max_tokens, tools, timeout_seconds, **kw)

        self.scenario(lambda b: [[get(b, "/metrics", intent_id="m", completion_conditions=["status_code:200"])],
                                 [get(b, "/fixtures/probe", intent_id="p", depends_on=["m"])]],
                      model=lambda b: Spy([[get(b, "/metrics", intent_id="m", completion_conditions=["status_code:200"])],
                                           [get(b, "/fixtures/probe", intent_id="p", depends_on=["m"])]]))
        import json
        self.assertTrue(any(any(item.get("intent_id") == "m" for item in json.loads(text)["intents"])
                            for text in seen[1:]), "the second planner call never saw intent 'm'")
        rows, deps = contracts(self.root)
        by = {r["intent_id"]: r["nid"] for r in rows}
        self.assertIn((by["m"], by["p"]), deps)


if __name__ == "__main__":
    unittest.main()
