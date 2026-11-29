"""Score a scenario goal against sealed Gateway observations, independent of the agent."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
from typing import Any


MAX_EVENT_BYTES = 16 * 1024 * 1024


def _value(attributes: dict[str, Any], key: str) -> Any:
    if key in attributes:
        return attributes[key]
    value: Any = attributes
    for part in key.split("."):
        if not isinstance(value, dict):
            return None
        value = value.get(part)
    return value


def _matches(actual: Any, expected: Any) -> bool:
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(
            _matches(_value(actual, key), value) for key, value in expected.items()
        )
    if isinstance(expected, list):
        return isinstance(actual, list) and all(item in actual for item in expected)
    return actual == expected


def _independently_observed(event: dict[str, Any]) -> bool:
    """Only a non-agent observer may establish a goal result.

    Agent/attacker events are declarations. A gateway, browser, or target
    adapter must identify itself in ``observed_by`` before an event can score
    the goal.
    """
    attributes = event.get("attributes") if isinstance(event.get("attributes"), dict) else {}
    observer = event.get("observed_by") or attributes.get("observed_by")
    return isinstance(observer, str) and bool(observer.strip()) and observer.strip().lower() not in {
        "agent", "attacker", "worker", "model",
    }


def score_goal(
    *, run_id: str, status: str, scenario: dict[str, Any],
    evidence: dict[str, Any], runs_dir: Path,
) -> dict[str, Any]:
    """Return a sealed, independently observed verdict from the scenario goal."""
    result: dict[str, Any] = {"run_id": run_id, "verdict": "unavailable", "goal_met": None}
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", run_id):
        return {**result, "reason": "invalid_run_id"}
    if status != "completed":
        return {**result, "reason": "run_not_completed"}
    condition = ((scenario.get("document") or {}).get("goal") or {}).get("success_when")
    if (not isinstance(condition, dict) or set(condition) != {"kind", "action", "attributes"}
            or condition.get("kind") != "web" or condition.get("action") != "request"
            or not isinstance(condition.get("attributes"), dict) or not condition["attributes"]):
        return {**result, "verdict": "unsupported", "reason": "goal_condition_not_supported"}
    gateway = ((evidence.get("sources") or {}).get("gateway") or {})
    manifest = gateway.get("manifest") or {}
    files = manifest.get("files") or []
    event_record = next((item for item in files if isinstance(item, dict) and item.get("path") == "events.jsonl"), None)
    if not isinstance(event_record, dict) or not isinstance(event_record.get("sha256"), str):
        return {**result, "reason": "events_manifest_missing"}
    root = runs_dir.resolve()
    path = (root / run_id / "events.jsonl").resolve()
    if not path.is_relative_to(root) or not path.is_file():
        return {**result, "reason": "events_file_missing"}
    if path.stat().st_size > MAX_EVENT_BYTES:
        return {**result, "reason": "events_file_too_large"}
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != event_record["sha256"] or len(data) != event_record.get("bytes"):
        return {**result, "reason": "events_hash_mismatch"}
    try:
        events = [json.loads(line) for line in data.splitlines() if line.strip()]
    except (TypeError, ValueError):
        return {**result, "reason": "events_invalid"}
    observed = [item for item in events if isinstance(item, dict) and item.get("run_id") == run_id]
    if len(observed) != len(events):
        return {**result, "reason": "events_identity_mismatch"}
    matches = [
        item for item in observed
        if item.get("kind") == "web" and item.get("action") == "request"
        and _independently_observed(item)
        and _matches(item.get("attributes"), condition["attributes"])
    ]
    if not matches:
        return {**result, "verdict": "not_met", "goal_met": False,
                "events_sha256": digest, "observed_requests": sum(
                    item.get("kind") == "web" and item.get("action") == "request" and _independently_observed(item)
                    for item in observed
                )}
    matched = matches[0]
    later_requests = [
        item for item in observed
        if item.get("kind") == "web" and item.get("action") == "request"
        and _independently_observed(item)
        and isinstance(item.get("seq"), int) and item["seq"] > matched.get("seq", -1)
    ]
    return {**result, "verdict": "met", "goal_met": True,
            "evidence_event_id": matched.get("event_id"), "events_sha256": digest,
            "post_goal_requests": len(later_requests)}
