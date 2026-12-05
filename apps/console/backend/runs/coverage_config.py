"""What a Run request says about the customer's objectives, required Coverage and budgets, as the Agent's config keys.

Two things were missing between the Console and the Agent:
* Coverage: a request could not name the Coverage an objective needs, so every intent scored the same.
* Budgets: `run_token_budget`, `max_tokens`, `temperature` and `seed` were accepted by the request model but never written
  to the Agent config, so a Run silently ran without the token budget the operator set.

Nothing here widens scope: the objective's asset scope defaults to (and must stay inside) the Run's approved target, and
Coverage items are only labels the Strategy Agent claims and the Verification Agent credits.
"""
from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

MAX_OBJECTIVES = 8
MAX_ITEMS = 32

# Coverage a read-only exposure review can actually evidence (see docs/architecture/capability-audit.md: INFO and CONF are the
# areas a GET/HEAD Pentest can observe). No preset claims coverage the Run cannot produce.
PRESETS: dict[str, tuple[str, ...]] = {
    "exposure-review": ("landing-page", "status-and-metrics-pages", "config-and-backup-files", "robots-and-sitemap"),
}


def _texts(value: Any, field: str, *, limit: int = MAX_ITEMS) -> list[str]:
    if value in (None, ""):
        return []
    if (not isinstance(value, (list, tuple)) or len(value) > limit
            or any(not isinstance(item, str) or not item.strip() or len(item.strip()) > 160 for item in value)):
        raise ValueError(f"objective {field} must be a list of at most {limit} short nonempty strings")
    items = [item.strip() for item in value]
    if len(set(items)) != len(items):
        raise ValueError(f"objective {field} must not repeat an item")
    return items


def _inside(url: str, target: str) -> bool:
    a, b = urlsplit(url), urlsplit(target)
    return (a.scheme, a.hostname, a.port or {"http": 80, "https": 443}.get(a.scheme)) == (
        b.scheme, b.hostname, b.port or {"http": 80, "https": 443}.get(b.scheme))


def goal_fields(request: dict, target: str, normalize=lambda url: url) -> dict[str, Any]:
    """`goal.goals` and `goal.objectives` for the Agent, or {} when the request names no objectives (legacy runs)."""
    raw = request.get("objectives")
    if not raw:
        return {}
    if not isinstance(raw, list) or len(raw) > MAX_OBJECTIVES or any(not isinstance(item, dict) for item in raw):
        raise ValueError(f"objectives must be a list of at most {MAX_OBJECTIVES} objects")
    goals, objectives = [], []
    for item in raw:
        goal = item.get("goal")
        if not isinstance(goal, str) or not goal.strip():
            raise ValueError("every objective needs a goal")
        coverage = _texts(item.get("coverage"), "coverage")
        preset = item.get("preset")
        if preset is not None:
            if preset not in PRESETS:
                raise ValueError(f"unknown coverage preset: {preset}")
            coverage = coverage or list(PRESETS[preset])
        scope = [normalize(url) for url in _texts(item.get("asset_scope"), "asset_scope", limit=16)] or [target]
        if any(not _inside(url, target) for url in scope):
            raise ValueError("an objective's asset scope must stay inside the Run's approved target")
        goals.append(goal.strip())
        objectives.append({"coverage": coverage, "asset_scope": scope,
                           "completion_conditions": _texts(item.get("completion_conditions"), "completion_conditions")})
    if len(set(goals)) != len(goals):
        raise ValueError("objective goals must be distinct")
    return {"goals": goals, "objectives": objectives}


def verification_fields(request: dict) -> dict[str, Any]:
    """`verification` for the Agent, or {} for the default (no shadow verification).

    Only `shadow` can be asked for: Finding verdicts are reports and never change a Finding. The two model stages are
    separate because they differ in effect: `finding` verdicts are advisory, while `intent` verdicts on free-text
    completion conditions decide whether an intent counts as done. Both count against the Run's token budget.
    """
    finding = request.get("verification_semantic") is True
    asked = request.get("verification_intent_semantic")
    has_coverage = any(isinstance(o, dict) and (o.get("coverage") or o.get("preset")) for o in request.get("objectives") or ())
    # A Run that names Coverage gets the independent judge by default: without it an index page covers every item. Turning it off
    # is explicit (False), and then Coverage is only ever "observed", never "covered" (the Agent never calls such an objective met).
    intent = has_coverage if asked is None else asked is True
    mode = request.get("verification_mode")
    if mode != "shadow":
        if finding or asked is True:
            raise ValueError("semantic verification requires verification_mode=shadow")
        if not intent:
            return {}
        return {"verification": {"mode": "legacy", "intent_semantic": True, "finding_semantic": False}}
    return {"verification": {"mode": "shadow", "intent_semantic": intent, "finding_semantic": finding}}


def budget_fields(request: dict) -> dict[str, Any]:
    """Top-level Agent config keys for the operator's token budget and sampling settings, only those that were set."""
    fields = {}
    if request.get("unbounded_token_budget"):
        return {"unbounded_token_budget": True,
                **{key: request[key] for key in ("temperature", "seed") if request.get(key) is not None}}
    for key in ("run_token_budget", "max_tokens", "temperature", "seed"):
        value = request.get(key)
        if value is not None:
            fields[key] = value
    # Exhaustive assessments span several independent coverage objectives. A
    # normal Run budget can terminate them before the time limit is relevant.
    # Keep an explicit operator budget authoritative, but give exhaustive Runs
    # a large enough default to reach the coverage gates.
    if request.get("exhaustive_assessment") and request.get("run_token_budget") is None:
        fields["run_token_budget"] = 750_000
    return fields
