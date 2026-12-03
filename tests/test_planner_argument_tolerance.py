"""The planner argument tolerance (inert `purpose`) must not loosen any input, scope or method contract.

Derived from the stored 44-case OWASP run: 62 of 78 rejected tool calls were an extra `purpose` on diagnostic_read_artifact or a
`purpose` over 300 characters on scoped_http_get. Only those two are tolerated; everything else stays refused.
"""
import json
from types import SimpleNamespace

import pytest

from tempera.agent.action_boundary import ActionScope
from tempera.agents.strategy.planner import (
    AssessmentPlanner, _PlanValidationError, _ToolArgumentsError, parse_artifact_read_intent, parse_http_read_intent,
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
