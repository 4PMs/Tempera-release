"""Canonical HTTP intents for the local assessment worker."""
from __future__ import annotations

import json

from tempera.agent.action_boundary import HttpAction

MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_FIELDS = {"kind", "method", "url", "purpose", "query", "headers", "body_kind", "body"}


def action_from_intent(value: dict) -> HttpAction:
    method = value["method"]
    if not isinstance(method, str):
        raise ValueError("invalid HTTP intent method")
    mutating = method in MUTATING_METHODS
    action = HttpAction(
        method, value["url"], value["purpose"],
        risk="medium" if mutating else "low", may_modify_state=mutating,
        query=value["query"], headers=value["headers"],
        body_kind=value["body_kind"], body=value["body"],
    )
    try:
        action.validate()
    except (TypeError, AttributeError) as exc:
        raise ValueError("invalid HTTP intent") from exc
    return action


def http_request_intent(url: str, purpose: str, method: str, *,
                        query: dict | None = None, headers: dict | None = None,
                        body_kind: str = "none", body: object = None) -> str:
    value = {
        "kind": "http_request", "method": method, "url": url, "purpose": purpose,
        "query": query if query is not None else {},
        "headers": headers if headers is not None else {},
        "body_kind": body_kind, "body": body,
    }
    action_from_intent(value)
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def parse_http_action_intent(text: str) -> dict:
    try:
        value = json.loads(text)
    except (TypeError, ValueError):
        raise ValueError("invalid HTTP intent") from None
    if not isinstance(value, dict):
        raise ValueError("invalid HTTP intent")
    if value.get("kind") == "http_get":
        if set(value) not in ({"kind", "url", "purpose"},
                              {"kind", "url", "purpose", "method"}):
            raise ValueError("invalid HTTP intent")
        value = {
            "kind": "http_get", "method": value.get("method", "GET"),
            "url": value.get("url"), "purpose": value.get("purpose"),
            "query": {}, "headers": {}, "body_kind": "none", "body": None,
        }
        if not isinstance(value["method"], str) or value["method"] not in {"GET", "HEAD"}:
            raise ValueError("invalid HTTP read intent")
    elif value.get("kind") != "http_request" or set(value) != _FIELDS:
        raise ValueError("invalid HTTP intent")
    if (not isinstance(value["url"], str)
            or not isinstance(value["purpose"], str)
            or not value["purpose"].strip()):
        raise ValueError("invalid HTTP intent")
    action_from_intent(value)
    return value
