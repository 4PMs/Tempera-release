"""The planner argument tolerance (inert `purpose`) must not loosen any input, scope or method contract.

Derived from the stored 44-case OWASP run: 62 of 78 rejected tool calls were an extra `purpose` on diagnostic_read_artifact or a
`purpose` over 300 characters on scoped_http_get. Only those two are tolerated; everything else stays refused.
"""
import json
from types import SimpleNamespace

import pytest

from tempera.agent.action_boundary import ActionScope
from tempera.agents.strategy.planner import (
    AssessmentPlanner, AssessmentPlannerError, _PlanValidationError, _ToolArgumentsError, parse_artifact_read_intent, parse_http_read_intent,
)

URL = "https://t.example:18443/benchmark/x/Test1.html"


def _planner():
    scope = ActionScope(allowed_hosts=("t.example",), allowed_protocols=("https",), allowed_ports=(18443,))
    p = AssessmentPlanner("https://t.example:18443/benchmark/x/", scope, evidence=None, model=None)
    p.refusals, p.scope_refusals, p.capability_refusals = [], [], []
    return p


def _run(name, args):
    p = _planner()
    call = SimpleNamespace(name=name, arguments=json.dumps(args), id="c1")
    return p, p._action_tool_call_plan([call], {"intents": []})


def test_artifact_read_accepts_inert_purpose_and_does_not_carry_it():
    _, plan = _run("diagnostic_read_artifact", {"name": "diagnostic-3.json", "purpose": "read the body"})
    assert len(plan.intents) == 1
    assert parse_artifact_read_intent(plan.intents[0].summary) == ("diagnostic-3.json", 0)   # purpose is not part of the intent


@pytest.mark.parametrize("args", [
    {"name": "diagnostic-3.json", "purpose": 5},                  # non-string purpose
    {"name": "diagnostic-3.json", "url": "https://t.example:18443/"},   # any other unknown field
    {"name": "diagnostic-3.json", "evidence_refs": ["a"]},
    {"name": "", "purpose": "x"},
    {"name": "d.json", "offset": -1, "purpose": "x"},
])
def test_artifact_read_other_invalid_input_still_rejected(args):
    with pytest.raises(_ToolArgumentsError):
        _run("diagnostic_read_artifact", args)


def test_overlong_purpose_is_shortened_but_url_is_unchanged():
    _, plan = _run("scoped_http_get", {"url": URL, "purpose": "p" * 900})
    method, url, purpose = parse_http_read_intent(plan.intents[0].summary)
    assert (method, url, len(purpose)) == ("GET", URL, 300)


@pytest.mark.parametrize("args", [
    {"url": URL, "purpose": "   "},                 # blank purpose still rejected
    {"url": URL, "purpose": 7},
    {"url": URL},                                   # missing purpose
    {"url": URL, "purpose": "x", "coverage": ["a"]},  # unknown field
    {"url": URL, "purpose": "x", "method": "TRACE-ish"},
])
def test_http_get_other_invalid_input_still_rejected(args):
    with pytest.raises((_ToolArgumentsError, _PlanValidationError)):
        _run("scoped_http_get", args)


@pytest.mark.parametrize("url", ["https://evil.example/a", "http://t.example:18443/a", "https://t.example:9999/a",
                                 "https://u:p@t.example:18443/a", "https://t.example:18443/a#frag"])
def test_overlong_purpose_never_widens_scope(url):
    p, plan = _run("scoped_http_get", {"url": url, "purpose": "p" * 900})
    assert plan.intents == ()                       # refused, nothing planned
    assert p.refusals


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE"])
def test_write_methods_still_refused_with_long_purpose(method):
    p, plan = _run("scoped_http_get", {"url": URL, "purpose": "p" * 900, "method": method})
    assert plan.intents == () and p.capability_refusals


# --- Diagnostic integrity: a rejection always leaves its reason on disk -------------------------------------------------------

import tempfile
from pathlib import Path

from tempera.agent.provider import PlannerToolCall


class _Model:
    model = "scripted"

    def __init__(self, calls):
        self.calls = calls

    def generate(self, system_prompt, user_prompt, max_tokens=None, tools=None, timeout_seconds=None, **kw):
        return SimpleNamespace(provider="scripted", model="scripted", content="", tool_calls=tuple(self.calls),
                               finish_reason="tool_calls", raw_response="{}", usage={"prompt_tokens": 1, "completion_tokens": 1})


def _state(**extra):
    return {**{"intents": [{"id": 1, "state": "done", "text": "x"}], "constraints": [], "goal": "g", "goals": [], "facts": [],
            "findings": [], "objectives": [], "edges": [], "open_goal_ids": [], "final": False}, **extra}


def _run_planner(calls, directory, **state):
    scope = ActionScope(allowed_hosts=("t.example",), allowed_protocols=("https",), allowed_ports=(18443,))
    planner = AssessmentPlanner("https://t.example:18443/benchmark/x/", scope, evidence=None, model=_Model(calls),
                                artifact_directory=Path(directory))
    try:
        planner(_state(**state))
    except AssessmentPlannerError:
        pass                    # a URL/scope problem ends the call; the diagnostics were written before that
    return Path(directory) / "planner-errors"


def test_invalid_json_arguments_leave_a_reason_file():
    with tempfile.TemporaryDirectory() as directory:
        errors = _run_planner([PlannerToolCall(call_id="c", name="scoped_http_get", arguments='{"url": "https://t.example:18443/a", ')], directory)
        files = sorted(errors.glob("tool-arguments-*.json"))
        assert files
        for path in files:
            record = json.loads(path.read_text(encoding="utf-8"))
            assert record["reason"] and "field_errors" not in record      # no field to blame: the reason is the only explanation


def test_field_errors_are_kept_and_reason_is_added():
    with tempfile.TemporaryDirectory() as directory:
        call = PlannerToolCall(call_id="c", name="diagnostic_read_artifact", arguments=json.dumps({"name": "d.json", "url": "x"}))
        record = json.loads(next((_run_planner([call], directory)).glob("tool-arguments-*.json")).read_text(encoding="utf-8"))
        assert record["field_errors"] == {"url": "unexpected field"} and record["reason"]


def test_unexpected_planner_validation_error_keeps_traceback():
    with tempfile.TemporaryDirectory() as directory:
        scope = ActionScope(allowed_hosts=("t.example",), allowed_protocols=("https",), allowed_ports=(18443,))
        planner = AssessmentPlanner(
            "https://t.example:18443/benchmark/x/", scope, evidence=None,
            model=_Model([PlannerToolCall(call_id="c", name="scoped_http_get", arguments="{}")]),
            artifact_directory=Path(directory),
        )

        def raise_type_error(*_args, **_kwargs):
            raise TypeError("synthetic planner failure")

        planner._tool_call_plan = raise_type_error
        with pytest.raises(AssessmentPlannerError, match="TypeError"):
            planner(_state())
        trace = next((Path(directory) / "planner-errors").glob("planner-validation-*.traceback.txt"))
        assert "TypeError: synthetic planner failure" in trace.read_text(encoding="utf-8")
