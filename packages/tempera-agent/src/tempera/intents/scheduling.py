"""Deterministic, explainable priority for choosing the next intent.

Hard constraints (dependencies, resource leases, ROE eligibility, budget) are enforced by the
caller *before* any score is computed; an intent that fails one is never scored. This module only
ranks the intents that are already allowed to run. It has no storage or model dependency, so the
weights and the reasoning behind every choice can be read, tested and recorded.
"""
from __future__ import annotations

import json
import hashlib
import re
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# Explicit, reviewable weights. `value = raw * weight`; a negative weight is a penalty.
DEFAULT_WEIGHTS: dict[str, float] = {
    "planner_priority": 1.0,     # the Strategy Agent's hint, deliberately small
    "objective_relevance": 10.0,  # intent serves an objective that is still open
    "coverage_gain": 25.0,        # each still-uncovered coverage item the intent claims to cover
    "expected_evidence": 4.0,     # evidence kinds the contract requires (capped)
    "cost": -3.0,                 # estimated request cost units
    "impact": -15.0,              # impact class the contract's ROE snapshot allows (read-only is 0)
    "duplicate": -60.0,           # same action already done or in flight
    "retry": -12.0,               # per earlier failed attempt of the same action
    "operator_steer": 40.0,       # planned for an operator's instruction: what the operator asked for goes first
}

_COST_UNITS = {"HEAD": 0.5, "GET": 1.0, "artifact": 0.25}
_IMPACT_RANK = {"none": 0, "read_only": 0, "low": 1, "medium": 2, "high": 3}
MAX_SEMANTIC_FAILURES = 3


@dataclass(frozen=True)
class ScoreComponent:
    name: str
    raw: float
    weight: float

    @property
    def value(self) -> float:
        return self.raw * self.weight

    def to_dict(self) -> dict:
        return {"name": self.name, "raw": self.raw, "weight": self.weight, "value": round(self.value, 4)}


@dataclass(frozen=True)
class Score:
    total: float
    components: tuple[ScoreComponent, ...]
    rationale: str

    def to_dict(self) -> dict:
        return {"total": round(self.total, 4), "rationale": self.rationale,
                "components": [item.to_dict() for item in self.components]}


def action_signature(text: str | None) -> str | None:
    """Stable identity of the external action an intent performs, or None when it performs none we recognise."""
    try:
        payload = json.loads(text or "")
    except (TypeError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    if payload.get("kind") in {"http_get", "http_request"} and isinstance(payload.get("url"), str):
        parts = urlsplit(payload["url"])
        # Query parameter values are dropped: a value variant of the same read is the same action family.
        names = urlencode([(name, "") for name in sorted({n for n, _ in parse_qsl(parts.query, keep_blank_values=True)})])
        path = parts.path or "/"
        if path != "/":
            path = path.rstrip("/") or "/"
        url = urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, names, ""))
        method = payload.get("method", "GET")
        if payload.get("kind") == "http_request" and payload.get("body_kind", "none") != "none":
            body = json.dumps(payload.get("body"), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            return f"{method} {url} body_sha256={hashlib.sha256(body.encode('utf-8')).hexdigest()}"
        return f"{method} {url}"
    if payload.get("kind") == "http_write" and isinstance(payload.get("url"), str):
        parts = urlsplit(payload["url"])
        path = parts.path or "/"
        if path != "/":
            path = path.rstrip("/") or "/"
        url = urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, "", ""))
        body = json.dumps(payload.get("body"), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return f"{payload.get('method', '')} {url} body_sha256={hashlib.sha256(body.encode('utf-8')).hexdigest()}"
    if payload.get("kind") == "artifact_read" and isinstance(payload.get("name"), str):
        return f"ARTIFACT {payload['name']}:{payload.get('offset', 0)}"
    return None


_VULNERABILITY_CLASSES = (
    ("command_injection", re.compile(r"\b(command|os|shell|rce|code)\s*injection\b|\brce\b", re.I)),
    ("sql_injection", re.compile(r"\bsql\s*injection\b|\bsqli\b", re.I)),
    ("xss", re.compile(r"\bxss\b|cross[- ]site\s+scripting", re.I)),
    ("ssrf", re.compile(r"\bssrf\b|server[- ]side\s+request\s+forgery", re.I)),
    ("path_traversal", re.compile(r"path[- ]traversal|directory[- ]traversal", re.I)),
    ("authz", re.compile(r"broken\s+access|idor|authorization|privilege\s+escalation|access\s+control", re.I)),
    ("authn", re.compile(r"authentication|login|session|credential|password", re.I)),
    ("sensitive_exposure", re.compile(r"secret|\.env|backup|sensitive|information\s+disclosure", re.I)),
    ("file_upload", re.compile(r"file\s+upload|unrestricted\s+upload", re.I)),
    ("deserialization", re.compile(r"deseriali[sz]ation", re.I)),
)


def vulnerability_class(text: str | None) -> str | None:
    """Extract a conservative semantic vulnerability tag from intent metadata."""
    try:
        payload = json.loads(text or "")
    except (TypeError, ValueError):
        payload = {}
    if not isinstance(payload, dict):
        return None
    explicit = payload.get("vulnerability_class")
    if isinstance(explicit, str) and re.fullmatch(r"[a-z][a-z0-9_]{1,48}", explicit.strip().lower()):
        return explicit.strip().lower()
    haystack = " ".join(str(payload.get(key, "")) for key in ("purpose", "url", "kind"))
    return next((name for name, pattern in _VULNERABILITY_CLASSES if pattern.search(haystack)), None)


def semantic_action_signature(text: str | None) -> str | None:
    """Action identity plus vulnerability class, when the intent states one."""
    signature = action_signature(text)
    tag = vulnerability_class(text)
    # Once a vulnerability class is explicit, payload/path variants share one
    # retry budget; otherwise retain the exact action identity.
    return f"vuln={tag}" if signature and tag else signature


def _cost_units(signature: str | None) -> float:
    if signature is None:
        return 1.0
    if signature.startswith("ARTIFACT"):
        return _COST_UNITS["artifact"]
    return _COST_UNITS.get(signature.split(" ", 1)[0], 1.0)


def score_intent(intent: dict, *, objectives: dict[str, dict], seen_signatures: set[str],
                 failed_attempts: dict[str, int], weights: dict[str, float] | None = None) -> Score:
    """Score one eligible intent. `objectives` maps objective_id -> {"open": bool, "gaps": [coverage items]}."""
    weights = {**DEFAULT_WEIGHTS, **(weights or {})}
    signature = semantic_action_signature(intent.get("text"))
    objective = objectives.get(intent.get("objective_id") or "")
    gaps = set(objective.get("gaps", ())) if objective else set()
    covers = set(intent.get("covers") or ())
    snapshot = intent.get("roe_snapshot") or {}
    impact = _IMPACT_RANK.get(str(snapshot.get("impact_level", "none")).lower(), 0) if isinstance(snapshot, dict) else 0
    raws = {
        "planner_priority": float(max(-10, min(10, intent.get("priority") or 0))),
        "objective_relevance": 1.0 if objective and objective.get("open") else 0.0,
        "coverage_gain": float(len(covers & gaps)),
        "expected_evidence": float(min(3, len(intent.get("required_evidence") or ()))),
        "cost": _cost_units(signature),
        "impact": float(impact),
        "duplicate": 1.0 if signature is not None and signature in seen_signatures else 0.0,
        "retry": float(failed_attempts.get(signature, 0)) if signature is not None else 0.0,
        "operator_steer": 1.0 if str(intent.get("plan_version") or "").startswith("steer-") else 0.0,
    }
    components = tuple(ScoreComponent(name, raws[name], weights[name]) for name in DEFAULT_WEIGHTS)
    total = sum(item.value for item in components)
    rationale = "; ".join(f"{item.name}={item.raw:g}x{item.weight:g}={item.value:+g}"
                          for item in components if item.raw)
    return Score(total, components, rationale or "no contributing factors")
