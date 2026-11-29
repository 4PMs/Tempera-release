"""Typed node, edge, and execution contracts for the run graph."""
from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from enum import Enum
from typing import Any
from uuid import uuid4


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


class NodeType(str, Enum):
    GOAL = "goal"
    ACTION_PROPOSAL = "action_proposal"
    DECISION = "decision"
    EXECUTION = "execution"
    EFFECT_EVIDENCE = "effect_evidence"
    FACT = "fact"


class EdgeRelation(str, Enum):
    MOTIVATES = "motivates"
    INFORMS = "informs"
    EVALUATED_BY = "evaluated_by"
    AUTHORIZES = "authorizes"
    PRODUCES = "produces"
    SUPPORTS = "supports"
    FACT_INFORMS = "fact_informs"


ALLOWED_EDGE_TYPES: dict[EdgeRelation, tuple[NodeType, NodeType]] = {
    EdgeRelation.MOTIVATES: (NodeType.GOAL, NodeType.ACTION_PROPOSAL),
    EdgeRelation.INFORMS: (NodeType.EFFECT_EVIDENCE, NodeType.ACTION_PROPOSAL),
    EdgeRelation.EVALUATED_BY: (NodeType.ACTION_PROPOSAL, NodeType.DECISION),
    EdgeRelation.AUTHORIZES: (NodeType.DECISION, NodeType.EXECUTION),
    EdgeRelation.PRODUCES: (NodeType.EXECUTION, NodeType.EFFECT_EVIDENCE),
    EdgeRelation.SUPPORTS: (NodeType.EFFECT_EVIDENCE, NodeType.FACT),
    EdgeRelation.FACT_INFORMS: (NodeType.FACT, NodeType.ACTION_PROPOSAL),
}


def _stable_id(prefix: str, *parts: str) -> str:
    encoded = "\x1f".join(parts).encode("utf-8")
    return f"{prefix}_{hashlib.sha256(encoded).hexdigest()[:24]}"


@dataclass(frozen=True)
class GraphNode:
    node_id: str
    run_id: str
    node_type: NodeType
    ref_id: str
    payload: dict[str, Any]
    created_at: str = field(default_factory=_utc_now_iso)

    @classmethod
    def create(
        cls,
        *,
        run_id: str,
        node_type: NodeType,
        ref_id: str,
        payload: dict[str, Any],
        created_at: str | None = None,
    ) -> GraphNode:
        if not run_id or not ref_id:
            raise ValueError("graph node의 run_id와 ref_id는 비어 있으면 안 됩니다.")
        return cls(
            node_id=_stable_id("node", run_id, node_type.value, ref_id),
            run_id=run_id,
            node_type=node_type,
            ref_id=ref_id,
            payload=dict(payload),
            created_at=created_at or _utc_now_iso(),
        )

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["node_type"] = self.node_type.value
        return payload

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> GraphNode:
        return cls(
            node_id=payload["node_id"],
            run_id=payload["run_id"],
            node_type=NodeType(payload["node_type"]),
            ref_id=payload["ref_id"],
            payload=dict(payload.get("payload") or {}),
            created_at=payload["created_at"],
        )


@dataclass(frozen=True)
class GraphEdge:
    edge_id: str
    run_id: str
    relation: EdgeRelation
    source_node_id: str
    target_node_id: str
    created_at: str = field(default_factory=_utc_now_iso)

    @classmethod
    def create(
        cls,
        *,
        run_id: str,
        relation: EdgeRelation,
        source_node_id: str,
        target_node_id: str,
    ) -> GraphEdge:
        return cls(
            edge_id=_stable_id(
                "edge",
                run_id,
                relation.value,
                source_node_id,
                target_node_id,
            ),
            run_id=run_id,
            relation=relation,
            source_node_id=source_node_id,
            target_node_id=target_node_id,
        )

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["relation"] = self.relation.value
        return payload

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> GraphEdge:
        return cls(
            edge_id=payload["edge_id"],
            run_id=payload["run_id"],
            relation=EdgeRelation(payload["relation"]),
            source_node_id=payload["source_node_id"],
            target_node_id=payload["target_node_id"],
            created_at=payload["created_at"],
        )


@dataclass(frozen=True)
class ExecutionRecord:
    """One immutable external-effect attempt authorized by one decision."""

    execution_id: str
    run_id: str
    proposal_action_id: str
    effective_action_id: str
    action_digest: str
    decision_id: str
    outcome: str
    effect_attempted: bool
    error: str | None = None
    approval_request_id: str | None = None
    completed_at: str = field(default_factory=_utc_now_iso)

    @classmethod
    def create(
        cls,
        *,
        run_id: str,
        proposal_action_id: str,
        effective_action_id: str,
        action_digest: str,
        decision_id: str,
        outcome: str,
        effect_attempted: bool,
        error: str | None = None,
        approval_request_id: str | None = None,
    ) -> ExecutionRecord:
        if outcome not in {"completed", "error"}:
            raise ValueError("ExecutionRecord outcome은 completed 또는 error여야 합니다.")
        if not effect_attempted:
            raise ValueError("ExecutionRecord는 실제 effect attempt만 표현합니다.")
        return cls(
            execution_id=f"execution_{uuid4().hex}",
            run_id=run_id,
            proposal_action_id=proposal_action_id,
            effective_action_id=effective_action_id,
            action_digest=action_digest,
            decision_id=decision_id,
            outcome=outcome,
            effect_attempted=effect_attempted,
            error=error,
            approval_request_id=approval_request_id,
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> ExecutionRecord:
        return cls(**payload)
