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
# never shown as protecting something it does not. Mirrors tempera.restraint.impact_policy; tests/test_roe_impact_preview.py keeps them equal.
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


def _reject_if_expired(validity: Mapping[str, Any], now: datetime | None = None) -> None:
    """Reject invalid, not-yet-valid, or expired policy windows."""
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
    if begins and begins > current:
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


def build_roe_snapshot(roe: Mapping[str, Any], layers: list[tuple[str, Mapping[str, Any]]] | None = None, *, now: datetime | None = None) -> dict[str, Any]:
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
    _reject_if_expired(compiled.get("validity") or {}, now)
    _validate_impact_policy(compiled.get("impact_policy"))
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
