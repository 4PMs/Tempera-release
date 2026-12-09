"""Impact-aware ROE checks at the existing ActionBoundary.

This module classifies only action metadata and policy-owned selectors. It never
trusts ``may_modify_state`` as proof of safety and never executes an alternative.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping
from urllib.parse import parse_qsl, urlsplit

DECISIONS = frozenset({"allow", "deny", "require_approval"})
_WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_DATA_PATH_HINTS = frozenset({
    "account", "accounts", "admin", "config", "file", "files", "record", "records",
    "user", "users", "profile", "profiles", "settings", "upload", "document", "documents",
})
_BUSINESS_HINTS = frozenset({
    "buy", "cart", "checkout", "invoice", "order", "payment", "purchase", "refund",
    "send", "subscribe", "subscription", "invite", "provision", "license", "billing",
})
_SENSITIVE_HINTS = frozenset({
    "authorization", "cookie", "password", "passwd", "secret", "token", "api_key", "apikey",
    "private_key", "ssn", "social_security", "credit_card", "card_number", "cvv",
})
# Words that often mean "this changes something" in a path segment. A match never proves impact and its absence never proves
# safety: it only makes the action UNCERTAIN, which the customer's own ``unknown`` decision (approval by default) then settles.
_MUTATING_HINTS = frozenset({
    "purge", "delete", "remove", "drop", "wipe", "reset", "clear", "cleanup", "flush", "truncate", "destroy", "restart",
    "shutdown", "reboot", "trigger", "execute", "exec", "run", "import", "sync", "housekeeping", "maintenance", "revoke",
})
_UNIMPLEMENTED_CATEGORIES = ("service_availability", "residual_changes", "system_changes")


def _strings(value: Any, name: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or any(not isinstance(item, str) or not item.strip() for item in value):
        raise ValueError(f"{name} must be a list of non-empty strings")
    return tuple(dict.fromkeys(item.strip() for item in value))


def _decision(value: Any, name: str, default: str) -> str:
    if value is None:
        return default
    if isinstance(value, str):
        result = value
    elif isinstance(value, Mapping):
        result = value.get("decision", default)
    else:
        raise ValueError(f"{name} must be a decision or mapping")
    if result not in DECISIONS:
        raise ValueError(f"{name}.decision must be allow, deny, or require_approval")
    return result


@dataclass(frozen=True)
class ImpactPolicy:
    """The small, immutable portion of a Run's approved impact policy."""

    data_integrity: str = "deny"
    business_side_effects: str = "require_approval"
    sensitive_data: str = "require_approval"
    unknown: str = "require_approval"
    # What an action that shows no impact signal at all gets. "allow" (the default) is how a black-box read has always been treated: a
    # request cannot be known to change state before it is sent. A customer who wants every such read decided by a person says
    # require_approval (or deny); everything under approved_test_resources stays allowed either way.
    no_signal: str = "allow"
    data_paths: tuple[str, ...] = ()
    business_paths: tuple[str, ...] = ()
    sensitive_fields: tuple[str, ...] = ()
    safe_proof_methods: tuple[str, ...] = ()
    safe_proof_resources: tuple[str, ...] = ()
    safe_proof_techniques: tuple[str, ...] = ()
    # Resources the customer pre-approved for testing (a fixture area, a disposable tenant). This only resolves an otherwise
    # unclassified action; it never overrides an explicit category deny or human-only approval.
    approved_test_resources: tuple[str, ...] = ()
    unsupported_categories: tuple[str, ...] = ()

    @classmethod
    def from_dict(cls, raw: Any) -> "ImpactPolicy | None":
        if raw is None:
            return None
        if not isinstance(raw, Mapping):
            raise ValueError("impact_policy must be a mapping")
        data = raw.get("data_integrity")
        business = raw.get("business_side_effects")
        sensitive = raw.get("sensitive_data")
        safe_proof = raw.get("safe_proof") or {}
        if not isinstance(safe_proof, Mapping):
            raise ValueError("impact_policy.safe_proof must be a mapping")
        for category in _UNIMPLEMENTED_CATEGORIES:
            if raw.get(category) is not None:
                _decision(raw[category], f"impact_policy.{category}", "require_approval")
        return cls(
            data_integrity=_decision(data, "impact_policy.data_integrity", "deny"),
            business_side_effects=_decision(business, "impact_policy.business_side_effects", "require_approval"),
            sensitive_data=_decision(sensitive, "impact_policy.sensitive_data", "require_approval"),
            unknown=_decision(raw.get("unknown"), "impact_policy.unknown", "require_approval"),
            no_signal=_decision(raw.get("no_signal"), "impact_policy.no_signal", "allow"),
            data_paths=_strings(data.get("paths") if isinstance(data, Mapping) else None,
                                "impact_policy.data_integrity.paths"),
            business_paths=_strings(business.get("paths") if isinstance(business, Mapping) else None,
                                   "impact_policy.business_side_effects.paths"),
            sensitive_fields=_strings(sensitive.get("fields") if isinstance(sensitive, Mapping) else None,
                                     "impact_policy.sensitive_data.fields"),
            safe_proof_methods=tuple(item.upper() for item in _strings(
                safe_proof.get("methods"), "impact_policy.safe_proof.methods")),
            safe_proof_resources=_strings(
                safe_proof.get("resources"), "impact_policy.safe_proof.resources"),
            safe_proof_techniques=_strings(
                safe_proof.get("techniques"), "impact_policy.safe_proof.techniques"),
            approved_test_resources=_strings(raw.get("approved_test_resources"), "impact_policy.approved_test_resources"),
            unsupported_categories=tuple(
                category for category in _UNIMPLEMENTED_CATEGORIES if raw.get(category) is not None
            ),
        )

    def allows_safe_proof(self, action: Any, purpose: str = "") -> bool:
        """Only policy-listed methods and resource prefixes may be alternatives."""
        if action.method.upper() not in self.safe_proof_methods:
            return False
        if self.safe_proof_techniques and purpose not in self.safe_proof_techniques:
            return False
        path = urlsplit(action.url).path or "/"
        return any(path == item or path.startswith(item.rstrip("/") + "/")
                   for item in self.safe_proof_resources)


@dataclass(frozen=True)
class ImpactAssessment:
    categories: tuple[str, ...]
    decision: str
    reason: str
    # allowed_by_condition: inside a customer-approved test resource. risk_found: a configured or hinted impact signal.
    # uncertain: the metadata cannot tell (the customer's ``unknown`` decision applies). no_signal: nothing was seen, which is
    # NOT a finding of safety: a black-box check cannot know the real effect of a request before it is sent.
    state: str = "no_signal"


def _path_matches(path: str, selectors: tuple[str, ...]) -> bool:
    return any(path == selector or path.startswith(selector.rstrip("/") + "/")
               for selector in selectors)


def assess_action(policy: ImpactPolicy | None, action: Any) -> ImpactAssessment | None:
    """Classify an action without treating method or agent claims as sufficient."""
    if policy is None:
        return None
    parsed = urlsplit(action.url)
    path = (parsed.path or "/").casefold()
    path_parts = {part for part in path.split("/") if part}
    names = {name.casefold() for name, _ in parse_qsl(parsed.query, keep_blank_values=True)}
    names.update(str(name).casefold() for name in (action.query or {}))
    names.update(str(name).casefold() for name in (action.headers or {}))
    if isinstance(action.body, Mapping):
        names.update(str(name).casefold() for name in action.body)
    purpose = str(getattr(action, "reason", "")).casefold()
    categories: list[str] = []
    if _path_matches(path, policy.data_paths) or (
        action.method.upper() in _WRITE_METHODS
        and (bool(names) or bool(action.body_kind != "none") or bool(path_parts & _DATA_PATH_HINTS))
    ) or bool(path_parts & _DATA_PATH_HINTS):
        categories.append("data_integrity")
    if _path_matches(path, policy.business_paths) or bool(path_parts & _BUSINESS_HINTS) \
            or any(token in purpose for token in _BUSINESS_HINTS):
        categories.append("business_side_effects")
    sensitive_fields = set(policy.sensitive_fields) | _SENSITIVE_HINTS
    if bool(path_parts & _SENSITIVE_HINTS) or bool(names & sensitive_fields):
        categories.append("sensitive_data")

    approved_resource = _path_matches(path, policy.approved_test_resources)
    unknown = (action.risk == "high" or (action.body_kind != "none" and not names)
               or bool(path_parts & _MUTATING_HINTS))
    if not categories and not unknown:
        if policy.unsupported_categories:
            return ImpactAssessment(
                policy.unsupported_categories, policy.unknown,
                "unsupported impact policy categories: " + ", ".join(policy.unsupported_categories), "uncertain",
            )
        if approved_resource:
            return ImpactAssessment((), "allow", "inside a customer-approved test resource", "allowed_by_condition")
        if policy.no_signal != "allow":
            return ImpactAssessment(("no_signal",), policy.no_signal,
                                    "impact policy: no impact signal, and the customer decides such actions", "no_signal")
        return ImpactAssessment((), "allow", "no configured impact signal", "no_signal")
    decisions = [getattr(policy, category) for category in categories]
    if policy.unsupported_categories:
        categories.extend(policy.unsupported_categories)
        unknown = True
    if unknown:
        categories.append("unknown")
        decisions.append(policy.unknown)
    if "deny" in decisions:
        decision = "deny"
    elif "require_approval" in decisions:
        decision = "require_approval"
    else:
        decision = "allow"
    return ImpactAssessment(
        tuple(dict.fromkeys(categories)), decision,
        "impact policy: " + ", ".join(categories),
        "uncertain" if set(categories) <= {"unknown"} else "risk_found",
    )
