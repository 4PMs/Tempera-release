"""Append-only audit records for action lifecycle decisions.

Audit records describe proposal, policy, approval, and dispatch decisions. They are
kept separate from ``EvidenceStore`` wire/effect artifacts and never authorize an
action.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from tempera.evidence.audit_record import AuditRecord, AuditStore
from tempera.evidence.envelope import (
    action_payload_digest,
    build_evidence_envelope,
    domain_for_action_type,
)
from tempera.evidence.redaction import redact_url
from tempera.state.agent_state import ActionProposal


@dataclass(frozen=True)
class ActionAuditRecord(AuditRecord):
    audit_id: str
    stage: str
    outcome: str
    action_type: str
    action_id: str | None
    action_digest: str
    decision_id: str | None = None
    reason: str | None = None
    normalized_target: dict[str, Any] | None = None
    approval_request_id: str | None = None
    approval_status: str | None = None
    principal_ref: str | None = None
    session_ref: str | None = None

    @property
    def record_id(self) -> str:
        return self.audit_id

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> ActionAuditRecord:
        return cls(
            **AuditRecord.common_fields_from_dict(payload),
            audit_id=payload["audit_id"],
            stage=payload["stage"],
            outcome=payload["outcome"],
            action_type=payload["action_type"],
            action_id=payload.get("action_id"),
            action_digest=payload["action_digest"],
            decision_id=payload.get("decision_id"),
            reason=payload.get("reason"),
            normalized_target=payload.get("normalized_target"),
            approval_request_id=payload.get("approval_request_id"),
            approval_status=payload.get("approval_status"),
            principal_ref=payload.get("principal_ref"),
            session_ref=payload.get("session_ref"),
        )


class ActionAuditStore(AuditStore[ActionAuditRecord]):
    """Store redacted action lifecycle records outside wire evidence."""

    def __init__(
        self,
        artifact_dir: str,
        secret_provider: Callable[[], tuple[str, ...]] | None = None,
        run_id: str | None = None,
    ) -> None:
        super().__init__(
            artifact_dir,
            subdirectory="action_audit",
            record_prefix="audit",
            record_type=ActionAuditRecord,
            secret_provider=secret_provider,
            run_id=run_id,
        )

    def record(
        self,
        action: ActionProposal,
        *,
        stage: str,
        outcome: str,
        decision_id: str | None = None,
        reason: str | None = None,
        approval_request_id: str | None = None,
        approval_status: str | None = None,
        principal_ref: str | None = None,
        session_ref: str | None = None,
        evidence_event_ids: tuple[str, ...] = (),
    ) -> ActionAuditRecord:
        audit_id = self._allocate_record_id()
        target = self._normalized_target(action)
        action_digest = action_payload_digest(action)
        record = ActionAuditRecord(
            audit_id=audit_id,
            record_kind="action_audit",
            run_id=self.run_id,
            stage=stage,
            outcome=outcome,
            action_type=action.action_type,
            action_id=action.action_id,
            action_digest=action_digest,
            decision_id=decision_id,
            evidence_envelope=build_evidence_envelope(
                record_id=audit_id,
                record_kind="action_audit",
                run_id=self.run_id,
                action_id=action.action_id,
                action_digest=action_digest,
                domain=domain_for_action_type(action.action_type),
            ).to_dict(),
            reason=reason,
            normalized_target=target,
            approval_request_id=approval_request_id,
            approval_status=approval_status,
            principal_ref=principal_ref,
            session_ref=session_ref or action.session_ref,
            evidence_event_ids=evidence_event_ids,
        )
        return self._persist(record)

    @staticmethod
    def _normalized_target(action: ActionProposal) -> dict[str, Any]:
        if action.action_type == "http_request":
            return {
                "method": action.method.upper(),
                "url": redact_url(action.url),
            }
        if action.action_type == "shell_command":
            return {"container_id": action.container_id}
        if action.action_type == "file_write":
            return {"path": action.path}
        if action.action_type == "mobile_device_baseline":
            return {"device_ref": action.device_ref}
        if action.action_type == "mobile_app_profile":
            return {"device_ref": action.device_ref, "package_name": action.package_name}
        return {}
