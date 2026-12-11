from tempera.agent.action_boundary import ActionScope
from tempera.agent.methodology import WorkerObservation
from tempera.agent.runner import _load_surface_candidates, _save_surface_candidates
from tempera.tools.worker_dispatch import _observed_api_operations
from tempera.agent.runner import _surface_candidates_from_observations
from tempera.agents.strategy.planner import AssessmentPlanner, http_get_intent


def test_worker_response_surfaces_are_projected_into_active_planner_context():
    candidates = _surface_candidates_from_observations(
        [{
            "target": "https://example.test/",
            "observed_scripts": ("/assets/app.js", "https://other.test/vendor.js"),
            "observed_forms": ({"action": "/api/contact", "method": "POST", "fields": ["email", "message"]},),
            "observed_action": {"value": "/api/contact"},
        }],
        "https://example.test/",
        ("example.test",),
    )
    assert [item["url"] for item in candidates] == [
        "https://example.test/assets/app.js",
        "https://example.test/api/contact",
    ]
    form_candidate = candidates[1]
    assert form_candidate["method"] == "POST"
    assert form_candidate["body_kind"] == "form"
    assert form_candidate["fields"] == "email,message"

    planner = AssessmentPlanner(
        "https://example.test/",
        ActionScope(("example.test",), ("https",), (443,)),
        None,
    )
    context = planner._context({
        "goal": "inspect",
        "goals": [],
        "facts": [],
        "findings": [],
        "intents": [],
        "objectives": [],
        "discovered_surface_candidates": candidates,
    })
    assert context["discovered_surface_candidates"] == candidates

    repeated_context = planner._context({
        "goal": "inspect",
        "goals": [],
        "facts": [],
        "findings": [],
        "intents": [{
            "id": 1,
            "state": "done",
            "text": http_get_intent("https://example.test/assets/app.js", "already inspected"),
        }],
        "objectives": [],
        "discovered_surface_candidates": candidates,
    })
    assert [item["url"] for item in repeated_context["discovered_surface_candidates"]] == [
        "https://example.test/api/contact",
    ]


def test_required_active_method_gets_a_synthetic_form_probe_from_observed_schema():
    planner = AssessmentPlanner(
        "https://example.test/",
        ActionScope(("example.test",), ("https",), (443,)),
        None,
        required_active_test_methods=("POST",),
    )
    result = planner._active_test_surface_fallback({
        "final": False,
        "closing": False,
        "intents": [],
        "discovered_surface_candidates": [{
            "url": "https://example.test/api/contact",
            "method": "POST",
            "body_kind": "form",
            "fields": "email,message",
        }],
    })
    assert result is not None
    assert len(result.intents) == 1
    assert '"method": "POST"' in result.intents[0].summary
    assert '"email": "assessment@example.invalid"' in result.intents[0].summary
    assert result.intents[0].methodology_id == "input-validation"


def test_openapi_operation_without_fields_gets_empty_json_probe():
    planner = AssessmentPlanner(
        "https://example.test/",
        ActionScope(("example.test",), ("https",), (443,)),
        None,
        required_active_test_methods=("PATCH",),
    )
    result = planner._active_test_surface_fallback({
        "final": False,
        "closing": False,
        "intents": [],
        "discovered_surface_candidates": [{
            "url": "https://example.test/users/1",
            "method": "PATCH",
            "body_kind": "json",
            "fields": "",
            "kind": "openapi_operation",
        }],
    })
    assert result is not None
    assert '"method": "PATCH"' in result.intents[0].summary
    assert '"body": {}' in result.intents[0].summary
    assert result.intents[0].methodology_id == "input-validation"


def test_form_schema_is_kept_in_persisted_worker_fact_without_values():
    observation = WorkerObservation(
        observation_id="obs-1",
        task_id=1,
        intent_id=1,
        tool="http_request",
        target="https://example.test/",
        methodology_id="http",
        methodology_version="1",
        source="test",
        outcome="success",
        observation_status="observed",
        observed_forms=({"action": "/api/contact", "method": "POST", "fields": ["email", "message"]},),
    )
    fact = observation.fact_text(url="https://example.test/", method="GET")
    assert "observed forms: POST /api/contact fields=[email,message]" in fact
    assert "assessment@example.invalid" not in fact


def test_planner_reports_missing_required_active_methods():
    planner = AssessmentPlanner(
        "https://example.test/",
        ActionScope(("example.test",), ("https",), (443,)),
        None,
        required_active_test_methods=("POST", "PUT", "PATCH"),
    )
    context = planner._context({
        "goal": "inspect",
        "goals": [],
        "facts": [],
        "findings": [],
        "intents": [],
        "objectives": [],
    })
    assert context["active_test_progress"] == {
        "required_methods": ["POST", "PUT", "PATCH"],
        "observed_methods": [],
        "missing_methods": ["POST", "PUT", "PATCH"],
        "instruction": "Do not claim active-test completion while missing_methods is non-empty.",
    }

    planned_only = {
        "goal": "inspect", "goals": [], "findings": [], "objectives": [],
        "facts": [], "edges": [],
        "intents": [{"id": 7, "state": "open", "text": '{"kind":"http_request","method":"POST","url":"https://example.test/api","purpose":"probe","body_kind":"form","body":{}}'}],
    }
    assert planner._context(planned_only)["active_test_progress"]["observed_methods"] == []


def test_goal_proof_is_refused_until_required_active_methods_are_observed():
    from tempera.agent.provider import PlannerToolCall

    planner = AssessmentPlanner(
        "https://example.test/",
        ActionScope(("example.test",), ("https",), (443,)),
        None,
        required_active_test_methods=("POST", "PUT"),
    )
    proofs = planner._proof_tool_calls((PlannerToolCall(
        "prove_goal", {"goal_id": 1, "evidence_id": 2, "reason": "done"}, "p1"
    ),), {
        "open_goal_ids": [1],
        "facts": [{"id": 2, "state": "confirmed"}],
        "findings": [],
        "intents": [],
    })
    assert proofs == ()
    assert "required active-test methods are missing: POST, PUT" in planner.refusals[-1]


def test_surface_candidates_survive_run_restart(tmp_path):
    path = tmp_path / "surface-candidates.json"
    candidates = [{
        "url": "https://example.test/api/contact",
        "method": "POST",
        "body_kind": "form",
        "fields": "email,message",
    }]
    _save_surface_candidates(path, candidates)
    assert _load_surface_candidates(path) == candidates


def test_openapi_put_patch_operations_reach_surface_queue_metadata():
    payload = (
        b'{"openapi":"3.0.0","paths":{"/users/{id}":'
        b'{"put":{"requestBody":{"content":{"application/json":'
        b'{"schema":{"type":"object"}}}}},'
        b'"patch":{"parameters":[{"name":"role","in":"query"}]}}}}'
    )
    operations = _observed_api_operations(payload, "https://example.test/openapi.json", "application/json")
    assert {item["method"] for item in operations} == {"PUT", "PATCH"}
    assert all(item["body_kind"] == "json" for item in operations)


def test_javascript_api_methods_reach_surface_queue_metadata():
    operations = _observed_api_operations(
        b'''fetch("/api/users/1", {method: "PATCH", body: JSON.stringify({role: "user"})});
            axios.put("/api/users/1", payload);''',
        "https://example.test/assets/app.js",
        "application/javascript",
    )
    assert {(item["method"], item["url"], item["kind"]) for item in operations} == {
        ("PATCH", "https://example.test/api/users/1", "javascript_operation"),
        ("PUT", "https://example.test/api/users/1", "javascript_operation"),
    }


def test_hidden_form_controls_are_not_used_for_synthetic_active_body():
    from tempera.tools.worker_dispatch import _observed_forms

    forms = _observed_forms(
        b'<form action="/contact" method="post">'
        b'<input type="hidden" name="csrf" value="server-token">'
        b'<input name="email" required></form>'
    )
    assert forms[0]["controls"][0]["hidden"] is True
    candidates = _surface_candidates_from_observations(
        [{"target": "https://example.test/", "observed_forms": forms}],
        "https://example.test/",
        ("example.test",),
    )
    assert candidates[0]["fields"] == "email"


def test_planner_prioritizes_missing_api_methods_over_static_scripts():
    planner = AssessmentPlanner(
        "https://example.test/",
        ActionScope(("example.test",), ("https",), (443,)),
        None,
        required_active_test_methods=("PATCH",),
    )
    context = planner._context({
        "goal": "inspect", "goals": [], "facts": [], "findings": [],
        "edges": [], "intents": [], "objectives": [],
        "discovered_surface_candidates": [
            {"url": "https://example.test/app.js", "kind": "html_script", "method": "GET"},
            {"url": "https://example.test/api/users/1", "kind": "javascript_operation", "method": "PATCH", "body_kind": "json"},
        ],
    })
    assert context["discovered_surface_candidates"][0]["method"] == "PATCH"


def test_planner_context_contains_deterministic_technique_request_shapes():
    planner = AssessmentPlanner(
        "https://example.test/",
        ActionScope(("example.test",), ("https",), (443,)),
        None,
    )
    context = planner._context({
        "goal": "inspect", "goals": [], "facts": [], "findings": [],
        "edges": [], "intents": [], "objectives": [],
        "discovered_surface_candidates": [{
            "url": "https://example.test/contact", "kind": "html_form", "method": "POST",
            "body_kind": "form", "fields": "email,message",
        }],
    })
    candidate = next(item for item in context["technique_probe_candidates"]
                     if item["technique_id"] == "input-validation")
    assert candidate["request"]["body"] == {
        "email": "assessment@example.invalid", "message": "assessment-boundary-probe",
    }
    assert candidate["execution"] == "governed_http"
