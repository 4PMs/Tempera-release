"""System-owned capability metadata and worker observations.

This is deliberately a small registry, not a second planner.  The registry
describes what an existing Worker tool may prove; it never widens scope or
authorizes an action.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any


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
    purpose="Observe an approved HTTP surface through the existing read-only boundary.",
    target_types=("root_page", "generic_endpoint", "metadata_api"),
    preconditions=("task asset or configured target", "ActionBoundary authorization"),
    allowed_tools=("scoped_http_get", "http_request"),
    required_observations=("status_code", "filtered_evidence_sha256"),
    completion_criteria=("filtered response captured", "or failure classified"),
    limitations=("does not establish exploitability or impact", "does not treat failure as absence"),
    roe_restrictions=("read-only request", "filtered response only", "existing RoE is authoritative"),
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


def build_worker_context(state: dict[str, Any], intent: dict[str, Any],
                         task_assets: list[dict[str, Any]], scope: Any) -> dict[str, Any]:
    """Build bounded, system-owned context; task links are not treated as scope authority."""
    return {
        "task_id": state.get("task_id"),
        "intent_id": intent.get("id"),
        "goal": state.get("goal", ""),
        "intent": intent.get("text", ""),
        "task_assets": [
            {
                key: asset.get(key)
                for key in ("id", "kind", "asset_key", "source", "source_summary", "source_node_id")
                if key in asset
            }
            for asset in task_assets
            if isinstance(asset, dict)
        ],
        "scope": {
            "allowed_hosts": list(getattr(scope, "allowed_hosts", ())),
            "allowed_protocols": list(getattr(scope, "allowed_protocols", ())),
            "allowed_ports": list(getattr(scope, "allowed_ports", ())),
        },
        "prior_fact_ids": [
            fact.get("id") for fact in state.get("facts", ())
            if isinstance(fact, dict) and fact.get("id") is not None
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
    evidence_sha256: str | None = None
    status_code: int | None = None
    action_id: str | None = None
    detail: str | None = None
    context: dict[str, Any] | None = None
    inference: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "observation_id": self.observation_id,
            "task_id": self.task_id,
            "intent_id": self.intent_id,
            "tool": self.tool,
            "methodology_id": self.methodology_id,
            "methodology_version": self.methodology_version,
            "source": self.source,
            "outcome": self.outcome,
            "observation_status": self.observation_status,
            "evidence_sha256": self.evidence_sha256,
            "status_code": self.status_code,
            "action_id": self.action_id,
            "detail": self.detail,
            "context": self.context,
            "inference": self.inference,
        }

    def fact_text(self, *, url: str | None = None, method: str | None = None,
                  artifact_name: str | None = None, offset: int | None = None) -> str:
        if artifact_name is not None:
            return (f"Observed artifact {artifact_name} page offset={offset} "
                    f"sha256={self.evidence_sha256}")
        return (f"Observed {method or 'GET'} {url or '<endpoint>'} returned HTTP "
                f"{self.status_code}; filtered evidence sha256={self.evidence_sha256}")


def classify_tool_outcome(status: str, *, status_code: int | None = None) -> tuple[str, str]:
    """Return (outcome, observation_status) without calling a model or target."""
    if status in {"filtered", "observed"}:
        return "success", "observed"
    if status in {"approval_required", "denied", "duplicate", "task_unavailable"}:
        return "policy_blocked", "not_observed"
    if status in {"filter_failed", "filter_capture_failed", "filter_internal_error"}:
        return "response_error", "partial" if status_code is not None else "unknown"
    if status == "transport_failed":
        return "execution_error", "unknown"
    if status in {"cancelled", "stopped"}:
        return "cancelled", "not_observed"
    return "observation_unavailable", "unknown"


def capability_summary(observations: list[dict[str, Any]], usage: dict[str, Any] | None) -> dict[str, Any]:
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
    }
