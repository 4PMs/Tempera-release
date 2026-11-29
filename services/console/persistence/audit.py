"""The audit trail of what is done to an environment, and who did it.

An environment carries what was agreed with a customer (who approved the test, which hosts and ports, which hours), so a change to it has to leave
a record that outlives the session: who, when, which fields, from what to what. Starting a Run against it is recorded too, and so is a start the
server refused, because "nobody could have started it" is only worth anything if the refusals are written down as well.

Shaped after the audit log of ARTEX's guard (a time, what was asked, allow or block, the reason), with what that one lacks for a record people may be
held to: it is kept on disk, it names the actor, it keeps the before and after of each field, and its rows are chained by hash so that a row edited or
removed afterwards shows up. The chain detects a careless edit of the database; someone who can rewrite every row after it can still rewrite the chain.

Personal data stays out: a contact is recorded by name and count, never by e-mail address or phone number.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

VALUE_LIMIT = 500
LIST_LIMIT = 50
GENESIS = "0" * 64

# What an environment's record is compared by: field -> the group it belongs to (what the history shows as the kind of change).
FIELDS: dict[str, str] = {
    "base_url": "details", "tenant": "details", "asset_type": "details", "stage": "details", "description": "details", "tags": "details",
    "excluded_hosts": "scope", "scope.allowed": "scope", "scope.ports": "scope", "scope.window": "scope", "scope.notes": "scope",
    "approval.status": "approval", "approval.approved_by": "approval", "approval.approved_at": "approval", "approval.valid_from": "approval", "approval.valid_until": "approval", "approval.reference": "approval",
    "contacts": "contacts",
}


def snapshot(environment: dict) -> dict[str, Any]:
    """The comparable fields of an environment's record, flat. Contacts are reduced to their names."""
    scope = environment.get("scope") or {}
    approval = environment.get("approval") or {}
    flat: dict[str, Any] = {
        "base_url": environment.get("base_url"), "tenant": environment.get("tenant"), "asset_type": environment.get("asset_type"), "stage": environment.get("stage"),
        "description": environment.get("description"), "tags": environment.get("tags") or [], "excluded_hosts": environment.get("excluded_hosts") or [],
        "scope.allowed": scope.get("allowed") or [], "scope.ports": scope.get("ports"), "scope.window": scope.get("window"), "scope.notes": scope.get("notes"),
        "contacts": [str(item.get("name") or "").strip() for item in environment.get("contacts") or []],
    }
    for key in ("status", "approved_by", "approved_at", "valid_from", "valid_until", "reference"):
        flat[f"approval.{key}"] = approval.get(key)
    return flat


def _norm(value: Any) -> Any:
    """Nothing, an empty text and an empty list are the same absence."""
    if value is None or value == "" or value == [] or value == {}:
        return ""
    if isinstance(value, str):
        return value.strip()
    return value


def _clip(value: Any) -> Any:
    if isinstance(value, str):
        return value if len(value) <= VALUE_LIMIT else value[:VALUE_LIMIT] + "…"
    if isinstance(value, list):
        clipped = [_clip(item) for item in value[:LIST_LIMIT]]
        return clipped + [f"… +{len(value) - LIST_LIMIT}"] if len(value) > LIST_LIMIT else clipped
    return value


def diff(before: dict[str, Any], after: dict[str, Any]) -> list[dict[str, Any]]:
    """The fields whose value changed, with the value before and after. `contacts` compares names only (and so can hide an edited e-mail address: it is not recorded)."""
    changes = []
    for field in FIELDS:
        old, new = _norm(before.get(field)), _norm(after.get(field))
        if old != new:
            changes.append({"field": field, "group": FIELDS[field], "before": _clip(old), "after": _clip(new)})
    return changes


def groups(changes: list[dict[str, Any]]) -> list[str]:
    return list(dict.fromkeys(item["group"] for item in changes))


def row_hash(previous: str, row: dict[str, Any]) -> str:
    """The hash of a row, chained to the one before it. Only the fields that carry meaning are hashed, in a fixed form."""
    body = {key: row[key] for key in ("seq", "at", "actor", "action", "entity_type", "entity_id", "changes", "detail")}
    return hashlib.sha256((previous + "|" + json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))).encode("utf-8")).hexdigest()
