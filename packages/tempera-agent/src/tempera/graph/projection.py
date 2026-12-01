"""Project the persisted run graph into the planner-facing AgentState."""
from __future__ import annotations

import base64

from tempera.graph.models import EdgeRelation, NodeType
from tempera.graph.overview import GraphOverview
from tempera.graph.store import GraphStore
from tempera.state.agent_state import AgentState, EvidenceRef


def project_graph_to_agent_state(store: GraphStore, state: AgentState) -> None:
    attempted_actions = list(state.attempted_actions)
    attempted_keys = set(state.attempted_action_keys)
    skipped_actions = list(state.skipped_actions)
    rejected_actions = list(state.rejected_actions)
    evidence_refs = list(state.evidence_refs)
    execution_evidence_links = list(state.execution_evidence_links)

    for execution in store.nodes(node_type=NodeType.EXECUTION):
        authorization_edges = store.incoming(
            execution.node_id,
            relation=EdgeRelation.AUTHORIZES,
        )
        if not authorization_edges:
            continue
        decision = store.get_node(authorization_edges[-1].source_node_id)
        evaluation_edges = store.incoming(
            decision.node_id,
            relation=EdgeRelation.EVALUATED_BY,
        )
        if not evaluation_edges:
            continue
        proposal = store.get_node(evaluation_edges[-1].source_node_id)
        action_key = _proposal_action_key(proposal.payload)
        if isinstance(action_key, str) and action_key not in attempted_keys:
            attempted_keys.add(action_key)
            attempted_actions.append(action_key)

    seen_denials = {
        (entry.get("action", ""), entry.get("reason", ""), "approval")
        for entry in rejected_actions
    }
    seen_denials.update(
        (entry.get("action", ""), entry.get("reason", ""), "")
        for entry in skipped_actions
    )
    for decision in store.nodes(node_type=NodeType.DECISION):
        if decision.payload.get("outcome") != "deny":
            continue
        evaluation_edges = store.incoming(
            decision.node_id,
            relation=EdgeRelation.EVALUATED_BY,
        )
        if not evaluation_edges:
            continue
        proposal = store.get_node(evaluation_edges[-1].source_node_id)
        action_key = _proposal_action_key(proposal.payload)
        reason = decision.payload.get("reason")
        if not isinstance(action_key, str) or not isinstance(reason, str):
            continue
        stage = str(decision.payload.get("stage") or "")
        dedup_key = (action_key, reason, stage)
        existing_key = (
            action_key,
            reason,
            "approval" if stage == "approval" else "",
        )
        if dedup_key in seen_denials or existing_key in seen_denials:
            continue
        seen_denials.add(dedup_key)
        seen_denials.add(existing_key)
        target = rejected_actions if stage == "approval" else skipped_actions
        target.append({"action": action_key, "reason": reason})

    seen_event_ids = {ref.event_id for ref in evidence_refs}
    seen_links = {
        (link.get("execution_id"), link.get("event_id"))
        for link in execution_evidence_links
    }
    for evidence in store.nodes(node_type=NodeType.EFFECT_EVIDENCE):
        payload = evidence.payload
        event_id = payload.get("event_id")
        summary = payload.get("summary")
        if not isinstance(event_id, str) or not isinstance(summary, str):
            continue
        if event_id not in seen_event_ids:
            evidence_refs.append(
                EvidenceRef(
                    event_id=event_id,
                    summary=summary,
                    action_id=payload.get("action_id"),
                    workflow_id=payload.get("workflow_id"),
                    step_id=payload.get("step_id"),
                    parent_event_id=payload.get("parent_event_id"),
                    session_ref=payload.get("session_ref"),
                    principal_ref=payload.get("principal_ref"),
                    proposal_decision=payload.get("proposal_decision"),
                    approval_request_id=payload.get("approval_request_id"),
                )
            )
            seen_event_ids.add(event_id)
        producing_edges = store.incoming(
            evidence.node_id,
            relation=EdgeRelation.PRODUCES,
        )
        if producing_edges:
            execution = store.get_node(producing_edges[-1].source_node_id)
            link_key = (execution.ref_id, event_id)
            if link_key not in seen_links:
                execution_evidence_links.append(
                    {
                        "execution_id": execution.ref_id,
                        "event_id": event_id,
                        "action_id": str(payload.get("action_id") or ""),
                    }
                )
                seen_links.add(link_key)

    state.attempted_action_keys = attempted_keys
    state.attempted_actions = attempted_actions
    state.skipped_actions = skipped_actions
    state.rejected_actions = rejected_actions
    state.evidence_refs = evidence_refs
    state.execution_evidence_links = execution_evidence_links
    state.graph_overview = GraphOverview.from_store(store).to_dict()


def _proposal_action_key(payload: dict[str, object]) -> str | None:
    encoded = payload.get("action_key_b64")
    if isinstance(encoded, str):
        try:
            return base64.b64decode(encoded.encode("ascii"), validate=True).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            return None
    action_key = payload.get("action_key")
    return action_key if isinstance(action_key, str) else None
