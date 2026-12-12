from types import SimpleNamespace

from tempera.runtime.config import build_initial_state
from tempera.state.surface_expansion import expand_surfaces_from_http_result


def _state():
    return build_initial_state({
        "target": {"url": "https://example.test/"},
        "scope": {},
        "goal": {"description": "inspect the approved web target"},
    })


def test_http_response_expansion_extracts_forms_and_scripts_into_state_queue():
    action = SimpleNamespace(method="GET", url="https://example.test/", action_id="a1")
    result = SimpleNamespace(
        error=None,
        response={
            "status_code": 200,
            "content_type": "text/html; charset=utf-8",
            "body_preview": (
                '<form action="/contact" method="post">'
                '<input name="email" required><textarea name="message"></textarea>'
                '</form><script src="/assets/app.js"></script>'
            ),
        },
    )

    candidates = expand_surfaces_from_http_result(action, result, "evt-1")
    state = _state()
    state.record_surface_expansion_candidates(candidates)

    urls = {candidate.discovered_url for candidate in state.surface_expansion_candidates}
    assert "https://example.test/contact" in urls
    assert "https://example.test/assets/app.js" in urls
    assert all(candidate.evidence_event_id == "evt-1" for candidate in state.surface_expansion_candidates)
    assert any(surface.url == "https://example.test/contact" for surface in state.attack_surfaces)


def test_expansion_does_not_turn_failed_response_into_a_queue_entry():
    action = SimpleNamespace(method="GET", url="https://example.test/", action_id="a1")
    result = SimpleNamespace(error="timeout", response={})
    assert expand_surfaces_from_http_result(action, result) == []
