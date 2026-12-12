"""Small, deterministic RoE contract helpers used at Run admission.

This is a contract and snapshot layer, not an execution engine.  It follows
default-deny and forbid-overrides-permit semantics while keeping the existing
scenario policy as data for downstream runtimes.
"""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from datetime import datetime
from typing import Any, Mapping
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class PolicyContractError(ValueError):
    """A policy cannot be safely admitted as an immutable Run snapshot."""


_IMPACT_DECISIONS = {"allow", "deny", "require_approval"}
_IMPACT_CATEGORIES = (
    "data_integrity", "service_availability", "sensitive_data",
    "business_side_effects", "residual_changes", "system_changes",
)


def _validate_impact_policy(value: Any) -> None:
    """Validate the small impact-aware extension without changing legacy ROE fields."""
    if value is None:
        return
    if not isinstance(value, Mapping):
        raise PolicyContractError("compiled_policy.impact_policy must be a mapping")
    for category in (*_IMPACT_CATEGORIES, "unknown", "no_signal"):
        item = value.get(category)
        if item is None:
            continue
        decision = item.get("decision") if isinstance(item, Mapping) else item
        if decision not in _IMPACT_DECISIONS:
            raise PolicyContractError(
                f"compiled_policy.impact_policy.{category} has an unsupported decision"
            )
        if isinstance(item, Mapping):
            for field in ("paths", "fields"):
                if field in item and (
                    not isinstance(item[field], list)
                    or any(not isinstance(entry, str) or not entry.strip() for entry in item[field])
                ):
                    raise PolicyContractError(
                        f"compiled_policy.impact_policy.{category}.{field} must be a string list"
                    )
    approved = value.get("approved_test_resources")
    if approved is not None and (
        not isinstance(approved, list) or any(not isinstance(entry, str) or not entry.strip() for entry in approved)
    ):
        raise PolicyContractError("compiled_policy.impact_policy.approved_test_resources must be a string list")
    safe_proof = value.get("safe_proof")
    if safe_proof is not None:
        if not isinstance(safe_proof, Mapping):
            raise PolicyContractError("compiled_policy.impact_policy.safe_proof must be a mapping")
        for field in ("methods", "resources", "techniques"):
            if field in safe_proof and (
                not isinstance(safe_proof[field], list)
                or any(not isinstance(entry, str) or not entry.strip() for entry in safe_proof[field])
            ):
                raise PolicyContractError(
                    f"compiled_policy.impact_policy.safe_proof.{field} must be a string list"
                )


# The Console validates a customer's impact policy when it is saved, with the same rules a Run is admitted under.
validate_impact_policy = _validate_impact_policy


# What the Agent's ActionBoundary enforces today, and what it only accepts. The Console states this next to a saved policy so a setting is
# never shown as protecting something it does not. Mirrors tempera.restraint.impact_policy; tests/roe/test_roe_impact_preview.py keeps them equal.
IMPACT_ENFORCED = ("data_integrity", "business_side_effects", "sensitive_data")
IMPACT_NOT_ENFORCED = ("service_availability", "residual_changes", "system_changes")
_IMPACT_DEFAULTS = {"data_integrity": "deny", "business_side_effects": "require_approval", "sensitive_data": "require_approval",
                    "unknown": "require_approval", "no_signal": "allow"}
_IMPACT_SELECTORS = {"data_integrity": "paths", "business_side_effects": "paths", "sensitive_data": "fields"}


def describe_impact_policy(value: Any) -> dict[str, Any] | None:
    """The impact policy as the Agent will read it from an approved snapshot, defaults filled in. None when the RoE has no impact policy
    (the Run then keeps its legacy behavior). Raises PolicyContractError for a policy the Agent could not apply."""
    if value is None:
        return None
    _validate_impact_policy(value)
    result: dict[str, Any] = {"categories": {}}
    for category, selector in _IMPACT_SELECTORS.items():
        item = value.get(category)
        decision = item.get("decision") if isinstance(item, Mapping) else item
        entry: dict[str, Any] = {"decision": decision or _IMPACT_DEFAULTS[category], "enforced": True}
        entry[selector] = list(item.get(selector, [])) if isinstance(item, Mapping) else []
        result["categories"][category] = entry
    for category in IMPACT_NOT_ENFORCED:
        item = value.get(category)
        result["categories"][category] = {
            "decision": (item.get("decision") if isinstance(item, Mapping) else item) if item is not None else None,
            "enforced": False,
        }
    for key in ("unknown", "no_signal"):
        item = value.get(key)
        result[key] = (item.get("decision") if isinstance(item, Mapping) else item) or _IMPACT_DEFAULTS[key]
    result["approved_test_resources"] = list(value.get("approved_test_resources") or [])
    proof = value.get("safe_proof") or {}
    result["safe_proof"] = {"methods": [m.upper() for m in proof.get("methods", [])],
                            "resources": list(proof.get("resources", [])), "techniques": list(proof.get("techniques", []))}
    result["not_enforced_set"] = [c for c in IMPACT_NOT_ENFORCED if value.get(c) is not None]
    return result


# --- What a customer sets besides Impact: testing areas, required protections, and what each setting actually does -------------------------

OBJECTIVE_AREAS = {"authentication": "Authentication", "authorization": "Authorization",
                   "input_validation": "Input Validation", "business_logic": "Business Logic"}
ENFORCEMENT_STATES = ("verified_enforcement", "verification_required", "recorded_only", "unsupported")


def _short_texts(value: Any, path: str, limit: int = 16) -> list[str]:
    if value in (None, ""):
        return []
    if not isinstance(value, list) or len(value) > limit or any(
            not isinstance(item, str) or not item.strip() or len(item.strip()) > 160 for item in value):
        raise PolicyContractError(f"{path} must be a list of at most {limit} short non-empty strings")
    return list(dict.fromkeys(item.strip() for item in value))


# Attack types a customer can rule out of a Run, as the RoE page names them. A technique is a boundary the customer draws, not a scenario.
FORBIDDEN_TECHNIQUES = {
    "auth_bypass": "authentication bypass", "session_token": "session and token attacks", "brute_force": "brute force",
    "priv_esc": "privilege escalation", "idor": "horizontal access (IDOR)", "lateral_movement": "lateral movement",
    "sqli": "SQL injection", "xss": "cross-site scripting", "cmd_injection": "command injection", "file_upload": "file upload attacks",
    "ssrf": "server-side request forgery", "payment_logic": "payment and order logic abuse", "workflow_bypass": "workflow bypass",
}


def _lines(value: Any, path: str) -> list[str]:
    """A list, or the one-per-line text the page keeps it as."""
    if isinstance(value, str):
        value = [line.strip() for line in value.splitlines() if line.strip()]
    return _short_texts(value, path)


def validate_objective_scope(value: Any) -> None:
    """The testing areas a RoE allows. The scenario that tests them is chosen per Run; this is only the boundary."""
    if value in (None, {}) or isinstance(value, list):  # a list is the legacy test-case shape, not an area boundary
        return
    if not isinstance(value, Mapping):
        raise PolicyContractError("objective_scope must be a mapping")
    areas = value.get("areas") or []
    if not isinstance(areas, list) or any(area not in OBJECTIVE_AREAS for area in areas):
        raise PolicyContractError("objective_scope.areas contains an unknown testing area")
    _lines(value.get("extra"), "objective_scope.extra")
    _lines(value.get("excluded"), "objective_scope.excluded")
    techniques = value.get("forbidden_techniques") or []
    if not isinstance(techniques, list) or any(item not in FORBIDDEN_TECHNIQUES for item in techniques):
        raise PolicyContractError("objective_scope.forbidden_techniques contains an unknown attack type")


def validate_required_protections(value: Any, *, enforceable: bool = True) -> None:
    """A protection the customer marked mandatory must be one the Runtime actually enforces.

    A draft may keep a requirement the Runtime cannot meet yet (`enforceable=False` checks only its shape): the customer's requirement is
    preserved and shown as an error to fix, and approval and Run admission, which check enforceability, refuse it."""
    if value in (None, []):
        return
    if not isinstance(value, list) or any(item not in _IMPACT_CATEGORIES for item in value):
        raise PolicyContractError("required_protections must list impact categories")
    if not enforceable:
        return
    unenforced = [item for item in value if item in IMPACT_NOT_ENFORCED]
    if unenforced:
        raise PolicyContractError(
            "required protection is not enforced by the Runtime: " + ", ".join(unenforced))


def _selector_matches(rule: Mapping[str, Any], url: str) -> bool:
    import ipaddress
    from urllib.parse import urlsplit
    parts = urlsplit(url if "://" in url else "http://" + url)
    host = (parts.hostname or "").lower()
    value = str(rule.get("value") or "").strip().lower()
    kind = str(rule.get("selector_type") or "domain")
    if not host or not value:
        return False
    if kind == "url":
        rule_parts = urlsplit(value if "://" in value else "http://" + value)
        path, prefix = parts.path or "/", rule_parts.path or "/"
        return (rule_parts.hostname or "") == host and (prefix == "/" or path == prefix or path.startswith(prefix.rstrip("/") + "/"))
    if kind == "cidr":
        try:
            return ipaddress.ip_address(host) in ipaddress.ip_network(value, strict=False)
        except ValueError:
            return False
    value = value.lstrip("*.")
    return host == value or (kind == "domain" and bool(rule.get("include_subdomains")) and host.endswith("." + value))


def _named_scope_rules(snapshot: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return [rule for rule in (snapshot.get("compiled_policy") or {}).get("scope_rules") or []
            if isinstance(rule, Mapping) and str(rule.get("value") or "").strip()]


def _absolute(value: str, target: str) -> str:
    from urllib.parse import urljoin
    text = value.strip()
    if text.startswith("/"):
        return urljoin(target, text)
    return text if "://" in text else "http://" + text


def validate_run_scope(snapshot: Mapping[str, Any], urls: list[str]) -> None:
    """A Run may narrow the approved targets, never widen them. A RoE with no named target keeps the legacy behaviour."""
    rules = _named_scope_rules(snapshot)
    if not rules:
        return
    outside = []
    for url in urls:
        denied = any(rule.get("access_level") == "excluded" and _selector_matches(rule, url) for rule in rules)
        allowed = any(rule.get("access_level") != "excluded" and _selector_matches(rule, url) for rule in rules)
        if denied or not allowed:
            outside.append(url)
    if outside:
        raise PolicyContractError("Run target is outside the approved RoE scope: " + ", ".join(outside[:3]))


def resolve_run_scope(snapshot: Mapping[str, Any], *, target: str | None, includes: list[str] | None = None,
                      excludes: list[str] | None = None, environment_url: str | None = None) -> dict[str, Any]:
    """The scope a contract-bound Run actually runs with: what the approved RoE allows, narrowed by what the Run asked for.

    The Run's own target wins; without one the registered environment's address is the target. Either must sit inside the approved
    scope, an exclusion beats an inclusion, and a Run that names no scope of its own inherits the approved paths. When no target can be
    found the scope is undecidable and the Run does not start. Returns `target`, `scope_include` and `scope_exclude` for the Run request;
    these reach the Agent's ScopeGuard unchanged, so the tool path enforces what was decided here.
    """
    from urllib.parse import urlsplit
    chosen = (target or "").strip() or (environment_url or "").strip()
    if not chosen:
        raise PolicyContractError("the effective scope cannot be decided: the Run names no target and its environment has no address")
    chosen = chosen if "://" in chosen else "http://" + chosen
    if not (target or "").strip():
        # The environment's address is the root of its host. A RoE that approves only paths of that host narrows the target to the first one.
        from urllib.parse import urlsplit as _split
        base = _split(chosen)
        paths = [_absolute(str(rule["value"]), chosen) for rule in _named_scope_rules(snapshot)
                 if rule.get("access_level") != "excluded" and str(rule.get("selector_type") or "") == "url"
                 and _split(_absolute(str(rule["value"]), chosen)).hostname == base.hostname]
        try:
            validate_run_scope(snapshot, [chosen])
        except PolicyContractError:
            if not paths:
                raise
            chosen = paths[0]
    asked = [_absolute(item, chosen) for item in includes or [] if isinstance(item, str) and item.strip()]
    validate_run_scope(snapshot, [chosen, *asked])
    rules = _named_scope_rules(snapshot)
    parts = urlsplit(chosen)
    origin = f"{parts.scheme}://{parts.netloc}"
    here = [rule for rule in rules if _selector_matches(rule, chosen)]
    exclude: list[str] = [item for item in excludes or [] if isinstance(item, str) and item.strip()]
    include = list(includes or [])
    if rules:
        for rule in rules:
            if rule.get("access_level") == "excluded" and str(rule.get("selector_type") or "") == "url":
                prefix = urlsplit(_absolute(str(rule["value"]), chosen))
                if prefix.hostname == parts.hostname and (prefix.path or "/") != "/":
                    exclude.append(f"{origin}{prefix.path}")
        if not include:
            allowed = [rule for rule in here if rule.get("access_level") != "excluded"]
            whole_host = any(str(rule.get("selector_type") or "domain") != "url" or (urlsplit(_absolute(str(rule["value"]), chosen)).path or "/") == "/"
                             for rule in allowed)
            if allowed and not whole_host:
                include = [f"{origin}{urlsplit(_absolute(str(rule['value']), chosen)).path}" for rule in allowed]
    return {"target": chosen, "scope_include": list(dict.fromkeys(include)), "scope_exclude": list(dict.fromkeys(exclude))}


class ObjectiveNeedsConfirmation(PolicyContractError):
    """A free-text objective the RoE neither approves nor contradicts: an operator has to confirm it before the Run starts."""


# What each approved area is called in an objective. Used to tell which area a free-text objective is about, never to widen one.
_AREA_WORDS = {
    "authentication": ("authentication", "login", "password", "credential", "인증", "로그인", "비밀번호"),
    "authorization": ("authorization", "access control", "privilege", "idor", "permission", "인가", "권한", "접근 제어"),
    "input_validation": ("input validation", "injection", "sql", "xss", "sanitiz", "입력값", "인젝션"),
    "business_logic": ("business logic", "workflow", "payment", "order", "비즈니스 로직", "결제", "주문"),
}


def _mentions(text: str, area: str) -> bool:
    return any(word in text for word in _AREA_WORDS[area])


def check_run_objectives(snapshot: Mapping[str, Any], objectives: list[Mapping[str, Any]] | None,
                         confirmed: list[str] | None = None) -> None:
    """The RoE's testing areas are the ceiling; a Run chooses a subset of them.

    An objective is accepted when it is an approved area or approved text, or reads as about only approved areas. It is refused when it
    touches an area the RoE does not approve or one it excludes. Anything else is free text the contract neither approves nor rules out,
    so it needs an operator's confirmation (`confirmed_objectives`) and is never allowed automatically. A RoE that approves no areas
    sets no ceiling and keeps the legacy behaviour.
    """
    scope = (snapshot.get("compiled_policy") or {}).get("objective_scope")
    if not isinstance(scope, Mapping) or not objectives:
        return
    approved = [area for area in scope.get("areas") or [] if area in OBJECTIVE_AREAS]
    approved_text = {text.casefold() for text in _lines(scope.get("extra"), "objective_scope.extra")}
    if not approved and not approved_text:
        return
    excluded = [text.casefold() for text in _lines(scope.get("excluded"), "objective_scope.excluded")]
    excluded += [FORBIDDEN_TECHNIQUES[item].casefold() for item in scope.get("forbidden_techniques") or [] if item in FORBIDDEN_TECHNIQUES]
    confirmed_text = {text.strip().casefold() for text in confirmed or [] if isinstance(text, str)}
    needs = []
    for item in objectives:
        goal = str(item.get("goal") or "").strip()
        text = goal.casefold()
        if not text:
            continue
        if any(term and term in text for term in excluded):
            raise PolicyContractError(f"objective conflicts with what the RoE excludes: {goal[:80]}")
        outside = [area for area in OBJECTIVE_AREAS if area not in approved and _mentions(text, area)]
        if outside:
            raise PolicyContractError(f"objective is outside the approved RoE objectives ({', '.join(outside)}): {goal[:80]}")
        if text in approved_text or any(text == f"assess {OBJECTIVE_AREAS[area]}".casefold() for area in approved) \
                or any(_mentions(text, area) for area in approved):
            continue
        if text in confirmed_text:
            continue
        needs.append(goal[:80])
    if needs:
        raise ObjectiveNeedsConfirmation("an operator must confirm objectives the RoE does not name: " + "; ".join(needs))


def with_area_coverage(snapshot: Mapping[str, Any], objectives: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A Run that picks an approved area by name (`Assess Authentication`) gets that area's Coverage when it named none."""
    approved = {f"assess {OBJECTIVE_AREAS[area]}".casefold(): OBJECTIVE_AREAS[area]
                for area in ((snapshot.get("compiled_policy") or {}).get("objective_scope") or {}).get("areas") or [] if area in OBJECTIVE_AREAS}
    result = []
    for item in objectives:
        label = approved.get(str(item.get("goal") or "").strip().casefold())
        if label and not item.get("coverage") and not item.get("preset"):
            item = {**item, "coverage": [f"{label}: surface", f"{label}: evidence"]}
        result.append(item)
    return result


def run_objectives(snapshot: Mapping[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    """The default objectives a Run takes from its RoE, and the areas it must stay out of. Both empty when the RoE names none."""
    scope = (snapshot.get("compiled_policy") or {}).get("objective_scope")
    if not isinstance(scope, Mapping):
        return [], []
    objectives = []
    for area in scope.get("areas") or []:
        label = OBJECTIVE_AREAS.get(area)
        if label:
            objectives.append({"goal": f"Assess {label}", "coverage": [f"{label}: surface", f"{label}: evidence"],
                               "completion_conditions": ["independent observation persisted"]})
    for text in _lines(scope.get("extra"), "objective_scope.extra"):
        objectives.append({"goal": text[:400], "coverage": [], "completion_conditions": []})
    excluded = _lines(scope.get("excluded"), "objective_scope.excluded")
    excluded += [f"attempt {FORBIDDEN_TECHNIQUES[item]}" for item in scope.get("forbidden_techniques") or [] if item in FORBIDDEN_TECHNIQUES]
    return objectives, list(dict.fromkeys(excluded))


def run_rate_limit(snapshot: Mapping[str, Any]) -> float | None:
    """The requests-per-second ceiling the customer set, which the Gateway enforces."""
    limits = (snapshot.get("compiled_policy") or {}).get("operational_limits") or {}
    value = limits.get("max_requests_per_second", limits.get("requests_per_second"))
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0 else None


def run_concurrency(snapshot: Mapping[str, Any]) -> int | None:
    """The most parallel workers a Run may use, which the Agent's worker pool is sized from."""
    limits = (snapshot.get("compiled_policy") or {}).get("operational_limits") or {}
    value = limits.get("max_concurrency", limits.get("concurrency"))
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 1 else None


def describe_enforcement(rules: Mapping[str, Any]) -> dict[str, Any]:
    """What each setting does today, read from the backend's own support list and never decided by the browser.

    verified_enforcement: the Runtime or Gateway refuses the action. verification_required: a control exists but is advisory or
    unproven end to end. recorded_only: stored and shown in reports; nothing enforces it. unsupported: accepted, never applied."""
    impact = rules.get("impact_policy") if isinstance(rules.get("impact_policy"), Mapping) else None
    items: list[dict[str, Any]] = []

    def add(item_id: str, state: str, configured: bool = True) -> None:
        items.append({"id": item_id, "state": state, "configured": configured})

    add("targets", "verified_enforcement", any(str(r.get("value") or "").strip() for r in rules.get("scope_rules") or [] if isinstance(r, Mapping)))
    scope = rules.get("objective_scope") if isinstance(rules.get("objective_scope"), Mapping) else {}
    add("objectives", "verified_enforcement", bool(scope.get("areas") or scope.get("extra")))
    add("objective_exclusions", "verification_required", bool(scope.get("excluded") or scope.get("forbidden_techniques")))
    for category in _IMPACT_CATEGORIES:
        add(f"impact.{category}", "unsupported" if category in IMPACT_NOT_ENFORCED else "verified_enforcement",
            impact is not None and impact.get(category) is not None)
    add("safe_verification", "verified_enforcement", bool(impact and impact.get("safe_proof")))
    limits = rules.get("operational_limits") if isinstance(rules.get("operational_limits"), Mapping) else {}
    add("rate_limit", "verified_enforcement", run_rate_limit({"compiled_policy": {"operational_limits": limits}}) is not None)
    add("concurrency", "verified_enforcement", run_concurrency({"compiled_policy": {"operational_limits": limits}}) is not None)
    for key, item_id in (("timeout_seconds", "timeout"), ("window_start", "run_window"),
                         ("allowed_days", "run_window"), ("source_ips", "source_ips")):
        if not any(entry["id"] == item_id for entry in items):
            add(item_id, "recorded_only", bool(limits.get(key)))
    add("stop_conditions", "recorded_only", bool(rules.get("stop_conditions")))
    add("test_credentials", "recorded_only", bool(rules.get("credential_policy")))
    data = rules.get("data_policy") if isinstance(rules.get("data_policy"), Mapping) else {}
    add("forbidden_resources", "verification_required", bool(data.get("forbidden_resources")))
    add("external_ai", "recorded_only", bool(data.get("external_ai")))
    add("data_handling", "recorded_only", bool(data))
    add("approval_contacts", "recorded_only", bool(rules.get("approval_policy")))
    state = {entry["id"]: entry["state"] for entry in items}
    unmet = [{"id": f"impact.{category}", "reason": "not_enforced"}
             for category in rules.get("required_protections") or []
             if state.get(f"impact.{category}") in ("recorded_only", "unsupported")]
    return {"items": items, "required_unmet": unmet}


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def content_hash(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def _strings(value: Any, path: str) -> list[str]:
    if not isinstance(value, list) or any(not isinstance(item, str) or not item.strip() for item in value):
        raise PolicyContractError(f"{path} must be a non-empty string list")
    return list(dict.fromkeys(item.strip() for item in value))


def _rule_values(value: Any, path: str) -> list[str]:
    if not isinstance(value, list):
        raise PolicyContractError(f"{path} must be a list")
    result: list[str] = []
    for item in value:
        if isinstance(item, str) and item.strip():
            result.append(item.strip())
        elif isinstance(item, Mapping):
            candidate = item.get("value") or item.get("action") or item.get("selector_type")
            if not isinstance(candidate, str) or not candidate.strip():
                raise PolicyContractError(f"{path} contains an unsupported rule")
            result.append(candidate.strip())
        else:
            raise PolicyContractError(f"{path} contains an unsupported rule")
    return list(dict.fromkeys(result))


def _selector(layer: Mapping[str, Any], group: str, key: str) -> list[str] | None:
    value = layer.get(group)
    if not isinstance(value, Mapping) or key not in value:
        return None
    raw = value[key]
    if raw == []:
        return []
    return _strings(raw, f"{group}.{key}")


def _layer_rules(layer: Mapping[str, Any], source: str) -> dict[str, Any]:
    allowed = layer.get("allowed") if isinstance(layer.get("allowed"), Mapping) else {}
    forbidden = layer.get("forbidden") if isinstance(layer.get("forbidden"), Mapping) else {}
    result: dict[str, Any] = {"source": source, "allow": {}, "deny": {}}
    for key in ("actions", "targets", "resources", "tools", "hosts", "methods"):
        if key in allowed:
            result["allow"][key] = [] if allowed[key] == [] else _strings(allowed[key], f"allowed.{key}")
        if key in forbidden:
            result["deny"][key] = [] if forbidden[key] == [] else _strings(forbidden[key], f"forbidden.{key}")
    targets = layer.get("targets")
    if isinstance(targets, Mapping):
        for key, decision in (("allow", "allow"), ("deny", "deny")):
            if key in targets:
                result[decision]["targets"] = _rule_values(targets[key], f"targets.{key}") if targets[key] else []
    actions = layer.get("actions")
    if isinstance(actions, Mapping):
        for key, decision in (("allow", "allow"), ("deny", "deny"), ("require_approval", "approval")):
            if key in actions:
                values = actions[key]
                if not isinstance(values, list):
                    raise PolicyContractError(f"actions.{key} must be a list")
                names = []
                for item in values:
                    if isinstance(item, str):
                        names.append(item)
                    elif isinstance(item, Mapping) and isinstance(item.get("action"), str):
                        names.append(item["action"])
                    else:
                        raise PolicyContractError(f"actions.{key} contains an unsupported rule")
                result["allow" if decision == "allow" else "deny" if decision == "deny" else "approval"]["actions"] = list(dict.fromkeys(names))
    return result


def compose_policy_layers(layers: list[tuple[str, Mapping[str, Any]]]) -> dict[str, Any]:
    """Compose known policy constraints; unsupported data is never an allow."""
    parsed = [_layer_rules(layer, source) for source, layer in layers]
    effective: dict[str, Any] = {"default_decision": "deny", "allow": {}, "deny": {}, "require_approval": {}}
    conflicts: list[dict[str, Any]] = []
    keys = sorted({key for item in parsed for key in (*item["allow"].keys(), *item["deny"].keys())})
    for key in keys:
        constraints = [item["allow"][key] for item in parsed if key in item["allow"]]
        allowed = list(constraints[0]) if constraints else None
        for constraint in constraints[1:]:
            allowed = [item for item in allowed or [] if item in constraint]
        permit_intersection = list(allowed) if allowed is not None else None
        denied = sorted({item for parsed_item in parsed for item in parsed_item["deny"].get(key, [])})
        overlap = sorted(set(allowed or ()).intersection(denied))
        if overlap:
            conflicts.append({"field": key, "values": overlap, "resolution": "deny", "sources": [item["source"] for item in parsed]})
        if allowed is not None:
            allowed = [item for item in allowed if item not in denied]
        if permit_intersection == [] and constraints:
            raise PolicyContractError(f"policy constraints conflict for {key}")
        if allowed is not None:
            effective["allow"][key] = sorted(allowed)
        if denied:
            effective["deny"][key] = denied
    approvals = sorted({value for item in parsed for value in item.get("approval", {}).get("actions", [])})
    if approvals:
        effective["require_approval"]["actions"] = [value for value in approvals if value not in effective["deny"].get("actions", [])]
    return {"effective": effective, "conflicts": conflicts, "sources": [item["source"] for item in parsed]}


def _reject_if_expired(validity: Mapping[str, Any], now: datetime | None = None, *, allow_upcoming: bool = False) -> None:
    """Reject invalid, not-yet-valid, or expired policy windows.

    ``allow_upcoming`` keeps the shape and the end of the window under scrutiny but accepts one that has not started
    yet: approving a RoE whose engagement begins tomorrow is what the list already calls "시작 전", and only a Run —
    not the approval — has to sit inside the window.
    """
    starts = validity.get("from")
    until = validity.get("until")
    if not starts and not until:
        return
    tz_name = str(validity.get("timezone") or "UTC")

    def parse(value: Any, label: str) -> datetime:
        try:
            result = datetime.fromisoformat(str(value))
        except ValueError as exc:
            raise PolicyContractError(f"RoE validity {label} date is invalid") from exc
        if result.tzinfo is None:
            try:
                result = result.replace(tzinfo=ZoneInfo(tz_name))
            except ZoneInfoNotFoundError as exc:
                raise PolicyContractError("RoE validity timezone is invalid") from exc
        return result

    begins = parse(starts, "start") if starts else None
    ends = parse(until, "end") if until else None
    if begins and ends and ends <= begins:
        raise PolicyContractError("RoE validity end must be after its start")
    current = now if now is not None and now.tzinfo is not None else datetime.now((ends or begins).tzinfo)
    if begins and begins > current and not allow_upcoming:
        raise PolicyContractError("approved RoE validity period has not started")
    if not ends:
        return
    if ends <= current:
        raise PolicyContractError("approved RoE validity period has expired")


def build_effective_roe(roe: Mapping[str, Any], compiled: Mapping[str, Any]) -> dict[str, Any]:
    """Normalize existing RoE fields without changing their meaning or storage shape."""
    impact = compiled.get("impact_policy")
    return {
        "schema_version": "effective-roe.v1",
        "source_fields": {
            "engagement_contract": ["company_id", "engagement_id", "label", "status", "version"],
            "asset_scope": ["environment_id", "rules.scope_rules"],
            "objective_scope": ["rules.objective_scope", "rules.test_cases"],
            "impact_scope": ["rules.impact_policy"],
            "advanced_action_restrictions": ["rules.action_rules", "rules.exceptions"],
            "operational_constraints": ["rules.operational_limits", "rules.stop_conditions"],
            "credential_data_handling": ["rules.credential_policy", "rules.data_policy"],
            "verification_constraints": ["rules.approval_policy", "rules.safe_proof", "rules.verification"],
        },
        "engagement_contract": {key: roe.get(key) for key in ("company_id", "engagement_id", "label", "status", "version")},
        "asset_scope": {"environment_id": roe.get("environment_id") or compiled.get("environment_id"),
                        "scope_rules": deepcopy(compiled.get("scope_rules") or [])},
        "objective_scope": deepcopy(compiled.get("objective_scope") or compiled.get("test_cases") or []),
        "required_protections": list(compiled.get("required_protections") or []),
        "impact_scope": {"policy": deepcopy(impact) if isinstance(impact, Mapping) else None,
                          "enforcement": describe_impact_policy(impact)},
        "advanced_action_restrictions": {"action_rules": deepcopy(compiled.get("action_rules") or []),
                                          "runtime_binding": "catalog_only_until_action_catalog_binding",
                                          "exceptions": deepcopy(compiled.get("exceptions") or [])},
        "operational_constraints": deepcopy(compiled.get("operational_limits") or {}),
        "credential_data_handling": {"credential_policy": deepcopy(compiled.get("credential_policy") or {}),
                                      "data_policy": deepcopy(compiled.get("data_policy") or {})},
        "verification_constraints": {"approval_policy": deepcopy(compiled.get("approval_policy") or {}),
                                      "safe_proof": deepcopy((impact or {}).get("safe_proof") if isinstance(impact, Mapping) else {})},
        "validity": deepcopy(compiled.get("validity") or {}),
        "execution_support": {
            "scope_rules": "snapshot_only",
            "action_rules": "catalog_only",
            "impact_policy": "runtime_enforced" if impact is not None else "not_configured",
            "unsupported_impact_categories": list(IMPACT_NOT_ENFORCED),
        },
    }


def build_roe_snapshot(roe: Mapping[str, Any], layers: list[tuple[str, Mapping[str, Any]]] | None = None, *, now: datetime | None = None,
                       allow_upcoming: bool = False) -> dict[str, Any]:
    """Validate an approved catalog row and return its immutable Run snapshot.

    A RoE with a Clause Registry (see ``roe_clauses.py``) can only bind here when its coverage is
    complete: no required clause left unsupported/ambiguous without an operator's recorded decision.
    A RoE with no registry at all (every RoE approved before that feature existed) is unaffected --
    this is the one place legacy and clause-tracked RoEs are told apart.
    """
    if roe.get("status") != "approved":
        raise PolicyContractError("only an approved RoE can be bound to a Run")
    if not isinstance(roe.get("id"), int) or not isinstance(roe.get("version"), int) or roe["version"] < 1:
        raise PolicyContractError("RoE id and version are required")
    rules = roe.get("rules")
    if not isinstance(rules, Mapping):
        raise PolicyContractError("approved RoE rules are missing")
    compiled = rules.get("compiled_policy")
    if not isinstance(compiled, Mapping) or compiled.get("schema_version") != "1.0":
        raise PolicyContractError("approved RoE has no supported compiled policy")
    _reject_if_expired(compiled.get("validity") or {}, now, allow_upcoming=allow_upcoming)
    _validate_impact_policy(compiled.get("impact_policy"))
    validate_objective_scope(compiled.get("objective_scope"))
    validate_required_protections(rules.get("required_protections") or compiled.get("required_protections"))
    registry = rules.get("clause_registry")
    if registry is None and compiled.get("clause_tracking_required"):
        # This document opted into clause tracking at draft time (see roe_clauses.py) but was
        # approved without ever compiling a registry. Treating that as "legacy, skip the gate"
        # would auto-complete coverage for a policy that explicitly asked not to be auto-completed.
        raise PolicyContractError("RoE declares clause tracking required but has no clause registry")
    if registry is not None:
        from . import clauses as roe_clauses  # optional in the standalone release
        if not isinstance(registry, Mapping) or registry.get("schema_version") != "roe-clause-registry.v1":
            raise PolicyContractError("approved RoE has an unsupported clause registry")
        roe_clauses.assert_coverage_complete(registry)
    base = deepcopy(dict(compiled))
    source_layers = [("engagement_roe", base), *(layers or [])]
    composition = compose_policy_layers(source_layers)
    if registry is not None:
        clauses = registry["clauses"]
        base["functional_scope"] = roe_clauses.derive_functional_scope(clauses)
        base["semantic_constraints"] = roe_clauses.derive_semantic_constraints(clauses)
    effective = build_effective_roe(roe, base)
    snapshot = {
        "schema_version": "roe-run-snapshot.v1",
        "policy_id": str(roe["id"]),
        "policy_version": roe["version"],
        "engagement_id": roe.get("engagement_id"),
        "company_id": roe.get("company_id"),
        "environment_id": roe.get("environment_id") or compiled.get("environment_id"),
        "validity": deepcopy(compiled.get("validity") or {}),
        "compiled_policy": base,
        "clause_registry": deepcopy(dict(registry)) if registry is not None else None,
        "composition": composition,
        "effective_roe": effective,
        "source_hashes": {"engagement_roe": roe.get("original_sha256") or content_hash(base)},
    }
    snapshot["policy_hash"] = content_hash(snapshot)
    return snapshot


def validate_run_binding(snapshot: Mapping[str, Any], environment_id: str | None) -> None:
    """Reject an explicit Run/engagement environment mismatch; preserve legacy unbound Runs."""
    policy_environment = snapshot.get("environment_id")
    requested = str(environment_id or "").strip()
    if policy_environment and requested and str(policy_environment) != requested:
        raise PolicyContractError("Run environment does not match the approved RoE environment")


def verify_snapshot(snapshot: Mapping[str, Any]) -> None:
    required = ("policy_id", "policy_version", "policy_hash", "compiled_policy", "composition")
    if any(key not in snapshot for key in required):
        raise PolicyContractError("policy snapshot is incomplete")
    copy = deepcopy(dict(snapshot))
    expected = copy.pop("policy_hash")
    if not isinstance(expected, str) or content_hash(copy) != expected:
        raise PolicyContractError("policy snapshot hash does not match its content")
