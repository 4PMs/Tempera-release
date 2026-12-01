"""Persist redacted, append-only audit records for LLM planner turns."""
from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Any

from tempera.evidence.audit_record import AuditRecord, AuditStore
from tempera.evidence.envelope import (
    action_payload_digest,
    build_evidence_envelope,
    domain_for_action_type,
)
from tempera.planner.model_response import model_response_json_type
from tempera.state.agent_state import ActionProposal, EvidenceRef


@dataclass(frozen=True)
class PlannerTurnAuditRecord(AuditRecord):
    turn_id: str
    step: int
    provider: str
    model: str
    outcome: str
    response_json_type: str
    response_sha256: str
    response_length: int
    performed_actions: tuple[str, ...]
    evidence_refs: tuple[dict[str, Any], ...]
    raw_response: str = ""
    proposed_action: dict[str, Any] | None = None
    proposed_action_id: str | None = None
    proposed_action_digest: str | None = None
    error: str | None = None
    response_source: str = "content"
    parse_path: str = "content_json"
    fallback_used: bool = False
    tool_call_count: int = 0
    selected_tool_name: str | None = None
    tool_arguments_json_type: str | None = None
    event_kind: str = "legacy"
    model_turn: int | None = None
    action_step: int | None = None
    assistant_text_original_length: int | None = None
    assistant_text_context_length: int | None = None
    correction_requested: bool = False

    @property
    def record_id(self) -> str:
        return self.turn_id

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> PlannerTurnAuditRecord:
        return cls(
            **AuditRecord.common_fields_from_dict(payload),
            turn_id=payload["turn_id"],
            step=payload["step"],
            provider=payload["provider"],
            model=payload["model"],
            outcome=payload["outcome"],
            response_json_type=payload["response_json_type"],
            response_sha256=payload["response_sha256"],
            response_length=payload["response_length"],
            performed_actions=tuple(payload.get("performed_actions") or ()),
            evidence_refs=tuple(payload.get("evidence_refs") or ()),
            raw_response=payload.get("raw_response", ""),
            proposed_action=payload.get("proposed_action"),
            proposed_action_id=payload.get("proposed_action_id"),
            proposed_action_digest=payload.get("proposed_action_digest"),
            error=payload.get("error"),
            response_source=payload.get("response_source", "content"),
            parse_path=payload.get("parse_path", "content_json"),
            fallback_used=payload.get("fallback_used", False),
            tool_call_count=payload.get("tool_call_count", 0),
            selected_tool_name=payload.get("selected_tool_name"),
            tool_arguments_json_type=payload.get("tool_arguments_json_type"),
            event_kind=payload.get("event_kind", "legacy"),
            model_turn=payload.get("model_turn"),
            action_step=payload.get("action_step"),
            assistant_text_original_length=payload.get(
                "assistant_text_original_length"
            ),
            assistant_text_context_length=payload.get(
                "assistant_text_context_length"
            ),
            correction_requested=payload.get("correction_requested", False),
        )


class PlannerTurnAuditStore(AuditStore[PlannerTurnAuditRecord]):
    """Store redacted model-turn metadata and original provider responses."""

    def __init__(
        self,
        artifact_dir: str,
        secret_provider: Callable[[], tuple[str, ...]] | None = None,
        run_id: str | None = None,
    ) -> None:
        super().__init__(
            artifact_dir,
            subdirectory="planner_turns",
            record_prefix="turn",
            record_type=PlannerTurnAuditRecord,
            secret_provider=secret_provider,
            run_id=run_id,
        )

    def record(
        self,
        *,
        step: int,
        provider: str,
        model: str,
        raw_response: str,
        performed_actions: Sequence[str],
        evidence_refs: Sequence[EvidenceRef],
        proposed_action: ActionProposal | None,
        outcome: str,
        error: str | None = None,
        response_source: str = "content",
        parse_path: str = "content_json",
        fallback_used: bool = False,
        tool_call_count: int = 0,
        selected_tool_name: str | None = None,
        tool_arguments_json_type: str | None = None,
        event_kind: str = "legacy",
        model_turn: int | None = None,
        action_step: int | None = None,
        assistant_text_original_length: int | None = None,
        assistant_text_context_length: int | None = None,
        correction_requested: bool = False,
    ) -> PlannerTurnAuditRecord:
        turn_id = self._allocate_record_id()
        evidence_ref_payloads = tuple(asdict(ref) for ref in evidence_refs)
        action_digest = (
            action_payload_digest(proposed_action)
            if proposed_action is not None
            else None
        )
        record = PlannerTurnAuditRecord(
            turn_id=turn_id,
            record_kind="planner_turn",
            run_id=self.run_id,
            step=step,
            provider=provider,
            model=model,
            outcome=outcome,
            response_json_type=self._json_type(raw_response),
            response_sha256=hashlib.sha256(raw_response.encode("utf-8")).hexdigest(),
            response_length=len(raw_response),
            evidence_envelope=build_evidence_envelope(
                record_id=turn_id,
                record_kind="planner_turn",
                run_id=self.run_id,
                action_id=(
                    proposed_action.action_id if proposed_action is not None else None
                ),
                action_digest=action_digest,
                domain=(
                    domain_for_action_type(proposed_action.action_type)
                    if proposed_action is not None
                    else None
                ),
            ).to_dict(),
            evidence_event_ids=tuple(ref.event_id for ref in evidence_refs),
            performed_actions=tuple(performed_actions),
            evidence_refs=evidence_ref_payloads,
            raw_response=raw_response,
            proposed_action=(
                proposed_action.to_dict() if proposed_action is not None else None
            ),
            proposed_action_id=(
                proposed_action.action_id if proposed_action is not None else None
            ),
            proposed_action_digest=action_digest,
            error=error,
            response_source=response_source,
            parse_path=parse_path,
            fallback_used=fallback_used,
            tool_call_count=tool_call_count,
            selected_tool_name=selected_tool_name,
            tool_arguments_json_type=tool_arguments_json_type,
            event_kind=event_kind,
            model_turn=model_turn,
            action_step=action_step,
            assistant_text_original_length=assistant_text_original_length,
            assistant_text_context_length=assistant_text_context_length,
            correction_requested=correction_requested,
        )
        return self._persist(record)

    @staticmethod
    def _json_type(raw_response: str) -> str:
        return model_response_json_type(raw_response)
