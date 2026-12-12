"""System-owned capability metadata and worker observations.

This is deliberately a small registry, not a second planner.  The registry
describes what an existing Worker tool may prove; it never widens scope or
authorizes an action.
"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Methodology:
    id: str
    version: str
    purpose: str
    target_types: tuple[str, ...]
    preconditions: tuple[str, ...]
    allowed_tools: tuple[str, ...]
    required_observations: tuple[str, ...]
    completion_criteria: tuple[str, ...]
    limitations: tuple[str, ...]
    roe_restrictions: tuple[str, ...]
    skill_refs: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "version": self.version,
            "purpose": self.purpose,
            "target_types": list(self.target_types),
            "preconditions": list(self.preconditions),
            "allowed_tools": list(self.allowed_tools),
            "required_observations": list(self.required_observations),
            "completion_criteria": list(self.completion_criteria),
            "limitations": list(self.limitations),
            "roe_restrictions": list(self.roe_restrictions),
            "skill_refs": list(self.skill_refs),
        }


_HTTP_OBSERVATION = Methodology(
    id="http_surface_observation",
    version="1",
    purpose="Observe an approved HTTP surface through the governed HTTP boundary.",
    target_types=("root_page", "generic_endpoint", "metadata_api"),
    preconditions=("task asset or configured target", "ActionBoundary authorization"),
    allowed_tools=("scoped_http_get", "http_request"),
    required_observations=("status_code", "filtered_evidence_sha256"),
    completion_criteria=("filtered response captured", "or failure classified"),
    limitations=("does not establish exploitability or impact", "does not treat failure as absence"),
    roe_restrictions=("state-changing requests require operator approval", "filtered response only", "existing RoE is authoritative"),
    skill_refs=("autonomous-diagnosis",),
)
_ARTIFACT_OBSERVATION = Methodology(
    id="diagnostic_artifact_observation",
    version="1",
    purpose="Read a verified local diagnostic artifact page without treating target text as instructions.",
    target_types=("root_page", "generic_endpoint", "metadata_api"),
    preconditions=("verified run manifest", "artifact name and offset"),
    allowed_tools=("diagnostic_read_artifact",),
    required_observations=("artifact_sha256", "page_offset", "evidence_sha256"),
    completion_criteria=("verified page captured", "or read failure classified"),
    limitations=("artifact content is untrusted target data", "does not establish exploitability or impact"),
    roe_restrictions=("read-only artifact access", "no target request", "existing RoE is authoritative"),
    skill_refs=("autonomous-diagnosis",),
)

METHODOLOGIES: dict[str, Methodology] = {
    item.id: item for item in (_HTTP_OBSERVATION, _ARTIFACT_OBSERVATION)
}
_TOOL_METHODS = {
    tool: _HTTP_OBSERVATION.id for tool in _HTTP_OBSERVATION.allowed_tools
}
_TOOL_METHODS.update({tool: _ARTIFACT_OBSERVATION.id for tool in _ARTIFACT_OBSERVATION.allowed_tools})


def methodology_for_tool(tool: str) -> Methodology | None:
    method_id = _TOOL_METHODS.get(tool)
    return METHODOLOGIES.get(method_id) if method_id else None


def _bounded_text(value: Any, limit: int) -> str:
    text = value if isinstance(value, str) else str(value or "")
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _intent_url(intent: dict[str, Any]) -> str | None:
    for token in str(intent.get("text", "")).split():
        if token.startswith(("http://", "https://")):
            return token.rstrip("),.;")
    return None


def _related_assets(task_assets: list[dict[str, Any]], intent: dict[str, Any]) -> list[dict[str, Any]]:
    target = _intent_url(intent)
    target_host = urlsplit(target).hostname.lower() if target and urlsplit(target).hostname else None
    selected = []
    for asset in task_assets:
        if not isinstance(asset, dict):
            continue
        asset_key = asset.get("asset_key")
        asset_host = urlsplit(asset_key).hostname.lower() if isinstance(asset_key, str) else None
        if target_host is None or asset_host is None or asset_host == target_host:
            selected.append(asset)
    return selected[:12]


def build_worker_context(state: dict[str, Any], intent: dict[str, Any],
                         task_assets: list[dict[str, Any]], scope: Any, *,
                         methodology: Methodology | None = None,
                         worker_observations: list[dict[str, Any]] = (),
                         fresh_only: bool = False) -> dict[str, Any]:
    """Build bounded, system-owned context; task links are not treated as scope authority."""
    related_assets = _related_assets(task_assets, intent)
    related_methodology = methodology.to_dict() if methodology is not None else None
    target = _intent_url(intent)
    target_host = urlsplit(target).hostname.lower() if target and urlsplit(target).hostname else None
    related_observations = [
        {
            key: item.get(key)
            for key in ("observation_id", "intent_id", "tool", "methodology_id", "target", "outcome",
                        "observation_status", "evidence_sha256", "action_id", "status_code",
                        "observed_scripts", "observed_action", "observed_fields",
                        "observed_role_fields", "write_action", "request_field_set",
                        "response_summary", "attempt_history", "attempt_history_hint",
                        "document_structure")
            if item.get(key) is not None
        }
        for item in worker_observations[-6:]
        if not fresh_only or item.get("intent_id") == intent.get("id")
        if not methodology or item.get("methodology_id") == methodology.id
        if target_host is None or not isinstance(item.get("target"), str)
        or (urlsplit(item["target"]).hostname or "").lower() == target_host
    ]
    related_fact_ids = {
        edge.get("target") for edge in state.get("edges", ())
        if isinstance(edge, dict) and edge.get("source") == intent.get("id")
        and edge.get("relation") == "yields"
    }
    confirmed_facts = [
        {"id": fact.get("id"), "text": _bounded_text(fact.get("text"), 240)}
        for fact in state.get("facts", ())
        if isinstance(fact, dict) and fact.get("state") == "confirmed"
        and isinstance(fact.get("text"), str)
        and fact.get("id") in related_fact_ids
    ][-6:]
    # Delegation like LangGraph's task(): the Worker gets the goal, RoE and the task's already-
    # confirmed findings, not the Strategy Agent's reasoning or the rest of the task graph. Bounded
    # the same way confirmed_facts is, so a long-running task cannot grow this per-intent context.
    related_findings = [
        {"id": finding.get("id"), "text": _bounded_text(finding.get("text"), 240)}
        for finding in state.get("findings", ())
        if isinstance(finding, dict) and finding.get("state") == "confirmed"
        and isinstance(finding.get("text"), str)
    ][-6:]
    policy = getattr(scope, "impact_policy", None)
    return {
        "task_id": state.get("task_id"),
        "intent_id": intent.get("id"),
        "goal": _bounded_text(state.get("goal"), 400),
        "intent": _bounded_text(intent.get("text"), 400),
        "objective_scope": {"goal": _bounded_text(state.get("goal"), 400)},
        "assigned_task": {
            "id": intent.get("id"),
            "owner": intent.get("owner"),
            "text": _bounded_text(intent.get("text"), 400),
        },
        "effective_roe": [
            {
                "kind": row.get("kind"),
                "text": _bounded_text(row.get("text"), 300),
            }
            for row in state.get("constraints", ())
            if isinstance(row, dict) and row.get("kind") in ("allow", "deny")
        ],
        "methodology": related_methodology,
        "task_assets": [
            {
                key: asset.get(key)
                for key in ("id", "kind", "asset_key", "source", "source_summary", "source_node_id")
                if key in asset
            }
            for asset in related_assets
        ],
        "related_observations": related_observations,
        "confirmed_facts": confirmed_facts,
        "related_findings": related_findings,
        "scope": {
            "allowed_hosts": list(getattr(scope, "allowed_hosts", ())),
            "allowed_protocols": list(getattr(scope, "allowed_protocols", ())),
            "allowed_ports": list(getattr(scope, "allowed_ports", ())),
        },
        "impact_scope": ({
            "data_integrity": policy.data_integrity,
            "business_side_effects": policy.business_side_effects,
            "sensitive_data": policy.sensitive_data,
            "unknown": policy.unknown,
            "unsupported_categories": list(policy.unsupported_categories),
        } if policy is not None else None),
        "prior_fact_ids": [
            fact_id for fact_id in sorted(related_fact_ids)
            if fact_id is not None
        ],
    }


@dataclass(frozen=True)
class WorkerObservation:
    observation_id: str
    task_id: int
    intent_id: int | None
    tool: str
    methodology_id: str | None
    methodology_version: str | None
    source: str
    outcome: str
    observation_status: str
    target: str | None = None
    evidence_sha256: str | None = None
    status_code: int | None = None
    action_id: str | None = None
    detail: str | None = None
    context: dict[str, Any] | None = None
    inference: bool = False
    # Set when an impact-restricted action was replaced by an approved alternative: what ran, and what it does not prove.
    safe_proof: dict[str, Any] | None = None
    # Correlation: references only. intent_id above is the TaskStore node id; intent_ref is the contract id.
    run_id: str | None = None
    objective_id: str | None = None
    intent_ref: str | None = None
    worker_id: str | None = None
    attempt_id: str | None = None
    # The raw ActionBoundary status (e.g. "denied", "duplicate", "task_unavailable") that `outcome` was derived
    # from, plus the ScopeGuard/RoE/impact-policy reference and human-readable reason when the boundary had one.
    # Kept so a stored observation never loses the specific cause behind a generic `outcome` bucket.
    boundary_status: str | None = None
    policy_ref: str | None = None
    policy_reason: str | None = None
    response_source: str | None = None
    communication_status: str | None = None
    filter_status: str | None = None
    # The evidence object with the response metadata (method, status, body_state, policy-filtered headers).
    response_meta_sha256: str | None = None
    observed_scripts: tuple[str, ...] = ()
    observed_forms: tuple[dict[str, Any], ...] = ()
    observed_action: dict[str, Any] | None = None
    observed_fields: tuple[dict[str, Any], ...] = ()
    observed_role_fields: tuple[dict[str, Any], ...] = ()
    write_action: str | None = None
    request_field_set: tuple[str, ...] = ()
    response_summary: str = ""
    attempt_history: tuple[dict[str, Any], ...] = ()
    attempt_history_hint: str | None = None
    document_structure: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        record = self._base_dict()
        for key in ("run_id", "objective_id", "intent_ref", "worker_id", "attempt_id",
                    "boundary_status", "policy_ref", "policy_reason", "response_source",
                    "communication_status", "filter_status", "response_meta_sha256"):
            if getattr(self, key) is not None:
                record[key] = getattr(self, key)
        if self.safe_proof is not None:
            record["safe_proof"] = deepcopy(self.safe_proof)
        if self.observed_scripts:
            record["observed_scripts"] = list(self.observed_scripts)
        if self.observed_forms:
            record["observed_forms"] = deepcopy(list(self.observed_forms))
        if self.observed_action is not None:
            record["observed_action"] = deepcopy(self.observed_action)
        if self.observed_fields:
            record["observed_fields"] = deepcopy(list(self.observed_fields))
        if self.observed_role_fields:
            record["observed_role_fields"] = deepcopy(list(self.observed_role_fields))
        if self.write_action is not None:
            record["write_action"] = self.write_action
        if self.request_field_set:
            record["request_field_set"] = list(self.request_field_set)
        if self.response_summary:
            record["response_summary"] = self.response_summary
        if self.attempt_history:
            record["attempt_history"] = deepcopy(list(self.attempt_history))
        if self.attempt_history_hint:
            record["attempt_history_hint"] = self.attempt_history_hint
        if self.document_structure is not None:
            record["document_structure"] = deepcopy(self.document_structure)
        return record

    def _base_dict(self) -> dict[str, Any]:
        return {
            "observation_id": self.observation_id,
            "task_id": self.task_id,
            "intent_id": self.intent_id,
            "tool": self.tool,
            "target": self.target,
            "methodology_id": self.methodology_id,
            "methodology_version": self.methodology_version,
            "source": self.source,
            "outcome": self.outcome,
            "observation_status": self.observation_status,
            "evidence_sha256": self.evidence_sha256,
            "status_code": self.status_code,
            "action_id": self.action_id,
            "detail": self.detail,
            "context": deepcopy(self.context),
            "inference": self.inference,
        }

    def fact_text(self, *, url: str | None = None, method: str | None = None,
                  artifact_name: str | None = None, offset: int | None = None,
                  tool_name: str | None = None, container_id: str | None = None) -> str:
        if artifact_name is not None:
            return (f"Observed artifact {artifact_name} page offset={offset} "
                    f"sha256={self.evidence_sha256}")
        if tool_name is not None:
            return (f"Ran kali_tool '{tool_name}' in container={container_id}; "
                    f"filtered evidence sha256={self.evidence_sha256}")
        text = (f"Observed {method or 'GET'} {url or '<endpoint>'} returned HTTP "
                f"{self.status_code}; filtered evidence sha256={self.evidence_sha256}")
        # Not labelled sha256=: finding and claim parsers treat every sha256= in a fact as a captured response body.
        if self.response_meta_sha256:
            text += f"; response metadata digest={self.response_meta_sha256}"
        if self.observed_scripts:
            text += "; observed script sources: " + ", ".join(self.observed_scripts)
        if self.observed_forms:
            form_summaries = []
            for item in self.observed_forms[:16]:
                controls = item.get("controls") or item.get("fields") or ()
                names = [str(control.get("name")) for control in controls
                         if isinstance(control, dict) and control.get("name") and not control.get("hidden")]
                if not names:
                    names = [str(control) for control in controls if isinstance(control, str) and control]
                form_summaries.append(
                    f"{item.get('method', 'GET')} {item.get('action', '')} fields=[{','.join(names)}]"
                )
            text += "; observed forms: " + ", ".join(form_summaries)
        if self.observed_action is not None:
            text += "; observed action: " + str(self.observed_action.get("value", ""))
        if self.observed_fields:
            text += "; observed fields: " + ", ".join(
                str(item.get("name")) for item in self.observed_fields[:32]
            )
        if self.document_structure is not None:
            text += "; html document blocks: " + str(
                len(self.document_structure.get("blocks", ()))
            )
        return text


def classify_tool_outcome(status: str, *, status_code: int | None = None) -> tuple[str, str]:
    """Return (outcome, observation_status) without calling a model or target.

    ``approval_required``/``denied`` are genuine ActionBoundary/ScopeGuard/RoE policy decisions: the action was
    evaluated and refused. ``duplicate`` (the same action was already attempted; the store's reservation is an
    idempotency guard, not a policy opinion) and ``task_unavailable`` (the run was paused/stopped when the
    reservation was attempted; a lifecycle state, not a policy opinion) must not be folded into the same
    ``policy_blocked`` bucket as those, or a capability summary's policy-block count silently includes retries
    and lifecycle races that never reached policy review.
    """
    if status in {"filtered", "observed"}:
        return "success", "observed"
    if status in {"approval_required", "denied"}:
        return "policy_blocked", "not_observed"
    if status == "duplicate":
        return "duplicate_action", "not_observed"
    if status == "task_unavailable":
        return "execution_unavailable", "not_observed"
    if status in {"filter_failed", "filter_capture_failed", "filter_internal_error"}:
        return "response_error", "partial" if status_code is not None else "unknown"
    if status == "transport_failed":
        return "execution_error", "unknown"
    if status in {"cancelled", "stopped"}:
        return "cancelled", "not_observed"
    return "observation_unavailable", "unknown"


def capability_summary(observations: list[dict[str, Any]], usage: dict[str, Any] | None, *,
                       task_id: int | None = None,
                       review_metrics: dict[str, int] | None = None) -> dict[str, Any]:
    outcomes = Counter(item.get("outcome", "unknown") for item in observations)
    states = Counter(item.get("observation_status", "unknown") for item in observations)
    by_methodology = Counter(item.get("methodology_id") or "unclassified" for item in observations)
    performed = sorted({item.get("methodology_id") for item in observations if item.get("methodology_id")})
    failed = sorted({item.get("methodology_id") for item in observations
                     if item.get("methodology_id") and item.get("outcome") != "success"})
    return {
        "baseline_commit": "9451fd0",
        "baseline_measured": False,
        "current_worker": {
            "observations": len(observations),
            "outcomes": dict(outcomes),
            "observation_status": dict(states),
            "evidence_linked": sum(bool(item.get("evidence_sha256")) for item in observations),
            "methodologies": dict(by_methodology),
            "methodology_contracts": {
                method_id: METHODOLOGIES[method_id].to_dict()
                for method_id in performed
                if method_id in METHODOLOGIES
            },
        },
        "coverage": {
            "performed": performed,
            "failed": failed,
            "unperformed": [],
            "unperformed_known": False,
            "note": "The existing Worker provides no declared methodology plan; omitted methods are not inferred.",
        },
        "cost": {
            key: usage.get(key) for key in ("calls_total", "total_tokens", "cost_usd", "cost_complete")
        } if isinstance(usage, dict) else None,
        "tokenomics": {
            "task_id": task_id,
            "measured": bool(isinstance(usage, dict) and usage.get("completeness") == "complete"),
            "run": ({
                key: usage.get(key) for key in (
                    "calls_total", "prompt_tokens", "completion_tokens", "total_tokens",
                    "cache_read_tokens", "cache_creation_tokens", "cost_usd", "cost_complete",
                )
            } if isinstance(usage, dict) else None),
            "agents": usage.get("by_agent", {}) if isinstance(usage, dict) else {},
            "models": usage.get("models", []) if isinstance(usage, dict) else [],
            "budget": usage.get("budget") if isinstance(usage, dict) else None,
            "worker_constraint_cache": review_metrics or {
                "cache_hits": 0, "cache_misses": 0, "model_calls_skipped": 0,
            },
        },
    }
