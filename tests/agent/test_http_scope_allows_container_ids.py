"""A Run's one `scope` dict is read by two independent schemas: runtime/config.py's
build_initial_state (which already knows about allowed_container_ids, the field
ScopeGuard enforces kali_tool/shell_command container_id against) and
agent/config.py's http_scope_options (a stricter allowlist for the HTTP action
boundary). Before this fix the second one did not know the field and rejected any
Run that combined HTTP scope with kali_tool, with "unsupported HTTP scope fields:
['allowed_container_ids']" — even though the Console and runtime/config.py both
treat it as a normal, already-supported field."""
from __future__ import annotations

from tempera.agent.config import http_scope_options


def test_allowed_container_ids_does_not_trip_the_http_scope_allowlist():
    config = {
        "scope": {
            "destructive_actions": False,
            "operator_forbidden": [],
            "allowed_container_ids": ["cve-2023-37999-agent-1"],
        }
    }
    rules, allow_variants = http_scope_options(config)
    assert rules == ()
    assert allow_variants is False


def test_a_genuinely_unknown_scope_field_is_still_rejected():
    config = {"scope": {"not_a_real_field": True}}
    try:
        http_scope_options(config)
    except ValueError as exc:
        assert "not_a_real_field" in str(exc)
    else:
        raise AssertionError("expected ValueError for an unknown scope field")
