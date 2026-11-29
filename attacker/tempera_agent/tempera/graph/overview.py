"""Bounded, planner-facing projection of the persisted run graph."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import Any

from tempera.graph.models import NodeType
from tempera.graph.store import GraphStore


@dataclass(frozen=True)
class GraphOverview:
    goal: dict[str, Any] | None
    facts: list[dict[str, Any]]
    recent_proposals: list[dict[str, Any]]
    recent_evidence: list[dict[str, Any]]
    counts: dict[str, int]
    omitted: dict[str, int]

    @classmethod
    def from_store(
        cls,
        store: GraphStore,
        *,
        max_facts: int = 20,
        max_recent: int = 10,
        max_chars: int = 6000,
    ) -> GraphOverview:
        if max_facts < 0 or max_recent < 0 or max_chars <= 0:
            raise ValueError("graph overview limits are invalid")

        all_nodes = store.nodes()
        grouped = {
            node_type: [node for node in all_nodes if node.node_type == node_type]
            for node_type in NodeType
        }
        counts = {
            node_type.value: len(grouped[node_type])
            for node_type in NodeType
        }
        goals = grouped[NodeType.GOAL]
        goal = None
        if goals:
            payload = goals[-1].payload
            goal = {
                "goal_id": goals[-1].ref_id,
                "description": _safe_text(payload.get("description")),
            }

        fact_nodes = grouped[NodeType.FACT]
        facts = [
            {
                "fact_id": node.ref_id,
                "fact_type": _safe_text(node.payload.get("fact_type")),
                "summary": _safe_text(node.payload.get("summary")),
                "evidence_event_id": _safe_text(
                    node.payload.get("evidence_event_id")
                ),
            }
            for node in fact_nodes[-max_facts:] if max_facts
        ]
        proposal_nodes = grouped[NodeType.ACTION_PROPOSAL]
        recent_proposals = [
            {
                "action_id": node.ref_id,
                "action_type": _safe_text(node.payload.get("action_type")),
                "target": _safe_target(node.payload.get("target")),
            }
            for node in proposal_nodes[-max_recent:] if max_recent
        ]
        evidence_nodes = grouped[NodeType.EFFECT_EVIDENCE]
        recent_evidence = [
            {
                "event_id": node.ref_id,
                "summary": _safe_text(node.payload.get("summary")),
            }
            for node in evidence_nodes[-max_recent:] if max_recent
        ]
        omitted = {
            "facts": max(0, len(fact_nodes) - len(facts)),
            "recent_proposals": max(0, len(proposal_nodes) - len(recent_proposals)),
            "recent_evidence": max(0, len(evidence_nodes) - len(recent_evidence)),
        }
        overview = cls(
            goal=goal,
            facts=facts,
            recent_proposals=recent_proposals,
            recent_evidence=recent_evidence,
            counts=counts,
            omitted=omitted,
        )
        return overview._fit(max_chars)

    def _fit(self, max_chars: int) -> GraphOverview:
        data = self.to_dict()
        while len(json.dumps(data, ensure_ascii=False)) > max_chars:
            removed = False
            for key, omitted_key in (
                ("recent_evidence", "recent_evidence"),
                ("recent_proposals", "recent_proposals"),
                ("facts", "facts"),
            ):
                values = data[key]
                if values:
                    values.pop(0)
                    data["omitted"][omitted_key] += 1
                    removed = True
                    break
            if not removed:
                if data["goal"] is not None:
                    data["goal"]["description"] = _truncate(
                        data["goal"].get("description"), 160
                    )
                break
        return GraphOverview(**data)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _safe_text(value: Any) -> str | None:
    return _truncate(value, 500) if isinstance(value, str) else None


def _truncate(value: str | None, limit: int) -> str | None:
    if value is None or len(value) <= limit:
        return value
    return value[: max(0, limit - 3)] + "..."


def _safe_target(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    allowed = ("method", "url", "container_id", "path")
    return {
        key: _safe_text(value[key])
        for key in allowed
        if isinstance(value.get(key), str)
    }
