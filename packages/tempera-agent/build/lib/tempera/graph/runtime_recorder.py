"""Runtime lifecycle adapter that writes the typed run graph."""
from __future__ import annotations

import base64
import hashlib
import json
from typing import Any

from tempera.decision.models import DecisionRecord
from tempera.evidence.redaction import redact_url
from tempera.executor.protocol import effect_attempted
from tempera.graph.models import EdgeRelation, ExecutionRecord, GraphNode, NodeType
from tempera.graph.store import GraphStore
from tempera.state.agent_state import ActionProposal


class RuntimeGraphRecorder:
    def __init__(self, store: GraphStore) -> None:
        self.store = store

    def record_goal(self, description: str) -> GraphNode:
        if not description.strip():
            raise ValueError("goal description은 비어 있으면 안 됩니다.")
        return self.store.add_node(
            GraphNode.create(
                run_id=self.store.run_id,
                node_type=NodeType.GOAL,
                ref_id="goal_primary",
                payload={
                    "goal_id": "goal_primary",
                    "description": description,
                },
            )
        )

    def record_fact(
        self,
        finding: Any,
        *,
        source_kind: str,
        evidence_event_id: str,
    ) -> GraphNode:
        evidence = self.store.find_node(NodeType.EFFECT_EVIDENCE, evidence_event_id)
        if evidence is None:
            raise ValueError(f"evidence node를 찾을 수 없습니다: {evidence_event_id}")
        finding_payload = finding.to_dict()
        finding_type = finding_payload.get("finding_type")
        if not isinstance(finding_type, str) or not finding_type:
            raise ValueError("fact 기록에는 finding_type이 필요합니다.")
        encoded = (
            f"{self.store.run_id}\x1f{source_kind}\x1f{evidence_event_id}\x1f{finding_type}"
        ).encode()
        fact_id = f"fact_{hashlib.sha256(encoded).hexdigest()[:24]}"
        summary = finding_payload.get("summary")
        if not isinstance(summary, str) or not summary:
            summary = finding_payload.get("reason") or finding_payload.get("title") or finding_type
        fact = self.store.add_node(
            GraphNode.create(
                run_id=self.store.run_id,
                node_type=NodeType.FACT,
                ref_id=fact_id,
                payload={
                    "fact_id": fact_id,
                    "fact_type": finding_type,
                    "summary": summary,
                    "source_kind": source_kind,
                    "evidence_event_id": evidence_event_id,
                    "action_id": finding_payload.get("action_id"),
                    "finding": json.loads(json.dumps(finding_payload, default=str)),
                },
            )
        )
        self.store.add_edge(EdgeRelation.SUPPORTS, evidence.node_id, fact.node_id)
        return fact

    def record_proposal(
        self,
        action: ActionProposal,
        *,
        action_key: str,
        planner_referenced_fact_ids: tuple[str, ...] = (),
    ) -> GraphNode:
        if action.action_id is None:
            raise ValueError("graph proposal 기록 전에 action_id가 필요합니다.")
        referenced_facts = []
        for fact_id in planner_referenced_fact_ids:
            fact = self.store.find_node(NodeType.FACT, fact_id)
            if fact is None:
                raise ValueError(f"fact node를 찾을 수 없습니다: {fact_id}")
            referenced_facts.append(fact)
        target: dict[str, Any]
        if action.action_type == "http_request":
            target = {"method": action.method.upper(), "url": redact_url(action.url)}
        elif action.action_type == "shell_command":
            target = {"container_id": action.container_id}
        else:
            target = {"path": action.path}
        proposal_payload = {
            "action_id": action.action_id,
            "action_type": action.action_type,
            "action_digest": action.typed_payload_digest(),
            "action_key": action_key,
            "target": target,
        }
        if action.action_type == "http_request":
            proposal_payload["action_key_b64"] = base64.b64encode(
                action_key.encode("utf-8")
            ).decode("ascii")
        proposal = self.store.add_node(
            GraphNode.create(
                run_id=self.store.run_id,
                node_type=NodeType.ACTION_PROPOSAL,
                ref_id=action.action_id,
                payload=proposal_payload,
            )
        )
        goal = self.store.find_node(NodeType.GOAL, "goal_primary")
        if goal is not None:
            self.store.add_edge(EdgeRelation.MOTIVATES, goal.node_id, proposal.node_id)
        for fact in referenced_facts:
            self.store.add_edge(EdgeRelation.FACT_INFORMS, fact.node_id, proposal.node_id)
        return proposal

    def record_decision(
        self,
        action: ActionProposal,
        decision: DecisionRecord,
    ) -> GraphNode:
        if action.action_id is None:
            raise ValueError("graph decision 기록 전에 action_id가 필요합니다.")
        proposal = self.store.find_node(NodeType.ACTION_PROPOSAL, action.action_id)
        if proposal is None:
            raise ValueError(f"proposal node를 찾을 수 없습니다: {action.action_id}")
        decision_node = self.store.add_node(
            GraphNode.create(
                run_id=self.store.run_id,
                node_type=NodeType.DECISION,
                ref_id=decision.decision_id,
                payload=decision.to_dict(),
                created_at=decision.created_at,
            )
        )
        self.store.add_edge(
            EdgeRelation.EVALUATED_BY,
            proposal.node_id,
            decision_node.node_id,
        )
        return decision_node

    def record_execution_and_evidence(
        self,
        action: ActionProposal,
        execution_result: Any,
        *,
        proposal_action_id: str,
        event_id: str,
        summary: str,
        approval_request_id: str | None = None,
        evidence_payload: dict[str, Any] | None = None,
    ) -> ExecutionRecord:
        if action.action_id is None:
            raise ValueError("graph execution 기록 전에 effective action_id가 필요합니다.")
        if not effect_attempted(execution_result):
            raise ValueError("graph execution node는 실제 effect attempt에만 생성됩니다.")
        decision = self._latest_authorizing_decision(proposal_action_id)
        error = (
            execution_result.get("error")
            if isinstance(execution_result, dict)
            else execution_result.error
        )
        record = ExecutionRecord.create(
            run_id=self.store.run_id,
            proposal_action_id=proposal_action_id,
            effective_action_id=action.action_id,
            action_digest=action.typed_payload_digest(),
            decision_id=decision.ref_id,
            outcome="completed" if error is None else "error",
            effect_attempted=True,
            error=error,
            approval_request_id=approval_request_id,
        )
        execution = self.store.add_node(
            GraphNode.create(
                run_id=self.store.run_id,
                node_type=NodeType.EXECUTION,
                ref_id=record.execution_id,
                payload=record.to_dict(),
                created_at=record.completed_at,
            )
        )
        self.store.add_edge(EdgeRelation.AUTHORIZES, decision.node_id, execution.node_id)
        evidence_data = {
            "event_id": event_id,
            "summary": summary,
            "action_id": action.action_id,
            "execution_id": record.execution_id,
        }
        evidence_data.update(evidence_payload or {})
        evidence = self.store.add_node(
            GraphNode.create(
                run_id=self.store.run_id,
                node_type=NodeType.EFFECT_EVIDENCE,
                ref_id=event_id,
                payload=evidence_data,
            )
        )
        self.store.add_edge(EdgeRelation.PRODUCES, execution.node_id, evidence.node_id)
        return record

    def _latest_authorizing_decision(self, proposal_action_id: str) -> GraphNode:
        proposal = self.store.find_node(NodeType.ACTION_PROPOSAL, proposal_action_id)
        if proposal is None:
            raise ValueError(f"proposal node를 찾을 수 없습니다: {proposal_action_id}")
        candidates: list[GraphNode] = []
        for edge in self.store.outgoing(
            proposal.node_id,
            relation=EdgeRelation.EVALUATED_BY,
        ):
            decision = self.store.get_node(edge.target_node_id)
            if decision.payload.get("outcome") == "allow":
                candidates.append(decision)
        if not candidates:
            raise ValueError(f"실행을 허가한 decision을 찾을 수 없습니다: {proposal_action_id}")
        return max(candidates, key=lambda node: (node.created_at, node.node_id))
