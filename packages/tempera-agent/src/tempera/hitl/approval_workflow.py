"""HITL Approval Workflow(프로젝트 지정 용어).

기존에는 `hitl_required`/`blocked_or_high_risk`로 분류된 후보가
Planner/Report에 "기록"만 되고 끝났다. 이 모듈은 그 후보에 대해
사람이 실제로 승인/거절할 수 있는 감사 가능한(audit-able) 흐름을
추가한다.

이 모듈은 다음을 절대 하지 않는다.
- action을 직접 실행하지 않는다(HttpExecutor/ExecutorRouter를 호출하지
  않는다). `ApprovalRequest`는 "실행 후보"일 뿐, 실행 결과가 아니다.
- 기본값으로 자동 승인/자동 실행을 하지 않는다.
  `ApprovalWorkflow.decide()`를 명시적으로 호출하지 않으면 모든
  요청은 `pending` 상태로 남는다.
- high-risk/blocked_or_high_risk 후보를 승인 후 실행 가능하게
  만들지 않는다. 이 단계에서는 그런 후보도 승인 요청 기록까지만
  허용하고, `execution_allowed_after_approval`은 구조적으로 항상
  `False`다.
- LLM 자기 보고를 승인 근거로 삼지 않는다. `ApprovalRequest`에는
  surface_type/policy/risk/scope_status처럼 관측/분류된 사실만
  담기며, LLM이 "이건 안전하다"고 적은 reason 문자열을 신뢰의
  근거로 사용하지 않는다.

승인/거절 기록은 Evidence(실제 HTTP 요청/응답)와 분리된 별도의
audit 기록이다 — `ApprovalStore`가 `artifacts/runs/<run_id>/approvals/`
아래에 저장한다.
"""
from __future__ import annotations

import hashlib
import json
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from tempera.decision.models import DecisionOutcome, DecisionRecord, DecisionStage
from tempera.scope.models import NormalizedTarget

STATUS_PENDING = "pending"
STATUS_APPROVED = "approved"
STATUS_REJECTED = "rejected"
STATUS_EXPIRED = "expired"
STATUS_NOT_EXECUTABLE = "not_executable"
STATUS_IN_FLIGHT = "in_flight"
STATUS_CONSUMED = "consumed"

ALLOWED_STATUSES = frozenset(
    {
        STATUS_PENDING,
        STATUS_APPROVED,
        STATUS_REJECTED,
        STATUS_EXPIRED,
        STATUS_NOT_EXECUTABLE,
        STATUS_IN_FLIGHT,
        STATUS_CONSUMED,
    }
)

DECISION_APPROVED = "approved"
DECISION_REJECTED = "rejected"
ALLOWED_DECISIONS = frozenset({DECISION_APPROVED, DECISION_REJECTED})

SOURCE_OPEN_ENDED_EXPANSION = "open_ended_expansion"
SOURCE_SCENARIO_PREVIEW = "scenario_preview"
SOURCE_MANUAL = "manual"
ALLOWED_SOURCES = frozenset(
    {SOURCE_OPEN_ENDED_EXPANSION, SOURCE_SCENARIO_PREVIEW, SOURCE_MANUAL}
)

DECIDED_BY_CONSOLE = "console"
DECIDED_BY_TEST = "test"
DECIDED_BY_MANUAL = "manual"

# blocked_or_high_risk 후보는 사람이 승인해도 이번 단계에서는 절대
# 실행되지 않는다. auto_readonly가 아닌 policy 중 hitl_required만
# (그리고 그 안에서도 read-only GET/HEAD + scope 안 + low risk일
# 때만) opt-in 실행을 고려할 수 있는 구조를 열어 둔다.
POLICIES_NEVER_EXECUTABLE_AFTER_APPROVAL = frozenset({"blocked_or_high_risk"})


def _utc_now_iso() -> str:
    """UTC 기준 ISO 8601 문자열 타임스탬프를 만든다."""
    return datetime.now(UTC).isoformat()


def _parse_utc_timestamp(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("approval expiry must be an ISO 8601 timestamp") from exc
    if parsed.tzinfo is None:
        raise ValueError("approval expiry must include a timezone")
    return parsed.astimezone(UTC)


@dataclass(frozen=True)
class ApprovalBinding:
    """Immutable authority dimensions covered by one approval decision."""

    action_type: str
    normalized_target: NormalizedTarget
    principal_ref: str | None
    session_ref: str | None
    typed_payload_digest: str
    impact_ceiling: str
    expires_at: str

    def __post_init__(self) -> None:
        if not self.action_type:
            raise ValueError("approval action_type must not be empty")
        if self.normalized_target.action_type != self.action_type:
            raise ValueError("approval action_type and normalized target must match")
        if len(self.typed_payload_digest) != 64:
            raise ValueError("typed payload digest must be a SHA-256 hex digest")
        try:
            int(self.typed_payload_digest, 16)
        except ValueError as exc:
            raise ValueError("typed payload digest must be a SHA-256 hex digest") from exc
        if self.impact_ceiling not in {"read_only", "state_change", "high_risk"}:
            raise ValueError("unsupported approval impact ceiling")
        _parse_utc_timestamp(self.expires_at)

    def fingerprint(self) -> str:
        value = {
            "action_type": self.action_type,
            "normalized_target": self.normalized_target.to_dict(),
            "principal_ref": self.principal_ref,
            "session_ref": self.session_ref,
            "typed_payload_digest": self.typed_payload_digest,
            "impact_ceiling": self.impact_ceiling,
            "expires_at": self.expires_at,
        }
        return hashlib.sha256(
            json.dumps(
                value,
                sort_keys=True,
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()


@dataclass
class ApprovalRequest:
    """사람 승인이 필요한 실행 후보 1건.

    이 dataclass는 "실행 후보"를 기술할 뿐, 실행 결과(status_code 등)를
    담지 않는다. 실행 결과는 여전히 Evidence Store의 책임이다.

    `request_id`는 deterministic할 필요는 없지만(같은 입력이라도 매번
    같은 값일 필요는 없음), 테스트에서 재현 가능하도록 순번 기반으로
    생성된다(`ApprovalWorkflow`가 부여).
    """

    request_id: str
    proposed_action_id: str | None
    source: str
    target_url: str
    method: str
    action_type: str
    surface_type: str | None
    policy: str | None
    risk: str
    may_modify_state: bool
    reason: str
    scope_status: str
    created_at: str = field(default_factory=_utc_now_iso)
    status: str = STATUS_PENDING
    approval_required: bool = True
    execution_allowed_after_approval: bool = False
    evidence_event_id: str | None = None
    source_url: str | None = None
    notes: list[str] = field(default_factory=list)
    request_fingerprint: str | None = None
    parameter_keys: list[str] = field(default_factory=list)
    session_ref: str | None = None
    normalized_target: dict[str, Any] | None = None
    principal_ref: str | None = None
    typed_payload_digest: str | None = None
    impact_ceiling: str | None = None
    expires_at: str | None = None
    consumed_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """artifact/report 저장을 위한 dict 변환."""
        return {
            "request_id": self.request_id,
            "proposed_action_id": self.proposed_action_id,
            "source": self.source,
            "target_url": self.target_url,
            "method": self.method,
            "action_type": self.action_type,
            "surface_type": self.surface_type,
            "policy": self.policy,
            "risk": self.risk,
            "may_modify_state": self.may_modify_state,
            "reason": self.reason,
            "scope_status": self.scope_status,
            "created_at": self.created_at,
            "status": self.status,
            "approval_required": self.approval_required,
            "execution_allowed_after_approval": self.execution_allowed_after_approval,
            "evidence_event_id": self.evidence_event_id,
            "source_url": self.source_url,
            "notes": list(self.notes),
            "request_fingerprint": self.request_fingerprint,
            "parameter_keys": list(self.parameter_keys),
            "session_ref": self.session_ref,
            "normalized_target": self.normalized_target,
            "principal_ref": self.principal_ref,
            "typed_payload_digest": self.typed_payload_digest,
            "impact_ceiling": self.impact_ceiling,
            "expires_at": self.expires_at,
            "consumed_at": self.consumed_at,
        }


def _resolve_scope_status(in_scope: bool) -> str:
    return "in_scope" if in_scope else "out_of_scope"


class ApprovalWorkflow:
    """ApprovalRequest 생성과 approval DecisionRecord 적용을 담당한다.

    이 클래스는 실행하지 않는다. `create_request()`는 `pending`
    상태의 `ApprovalRequest`만 만들고, `decide()`는 그 요청에
    approval-stage `DecisionRecord`를 적용해 상태를 바꿀 뿐이다. 어디에도
    HttpExecutor/ExecutorRouter를 호출하는 코드가 없다.

    기본값은 항상 "자동 승인 없음"이다 — `decide()`를 아무도 호출하지
    않으면 모든 요청은 `pending`으로 남는다.
    """

    def __init__(self) -> None:
        self._next_request_number = 1
        self.requests: dict[str, ApprovalRequest] = {}
        self.decisions: dict[str, DecisionRecord] = {}
        self._terminal_statuses: dict[str, str] = {}
        self._in_flight_request_ids: set[str] = set()
        self._lock = threading.RLock()

    def _next_request_id(self) -> str:
        request_id = f"approval_{self._next_request_number:04d}"
        self._next_request_number += 1
        return request_id

    def create_request(
        self,
        *,
        proposed_action_id: str | None,
        source: str,
        target_url: str,
        method: str,
        action_type: str,
        surface_type: str | None,
        policy: str | None,
        risk: str,
        may_modify_state: bool,
        reason: str,
        in_scope: bool,
        evidence_event_id: str | None = None,
        source_url: str | None = None,
        web_post_fingerprint: str | None = None,
        web_post_opt_in: bool = False,
        parameter_keys: list[str] | None = None,
        session_ref: str | None = None,
        approval_binding: ApprovalBinding | None = None,
        approval_executable: bool = False,
    ) -> ApprovalRequest:
        """새 ApprovalRequest를 만들어 `pending` 상태로 등록한다.

        Legacy GET/HEAD 및 explicit POST 조건 외에도, immutable typed
        `approval_binding`과 `approval_executable=True`가 제공된 요청은
        forbidden policy가 아니고 scope 안일 때 실행 후보가 될 수 있다.
        실제 권한은 mutable request 필드가 아니라 승인 decision에 저장된
        binding fingerprint와 atomic lifecycle에서 결정된다.

        이 필드가 True라고 해서 실제로 실행되는 것은 아니다 — 그저
        "opt-in 설정이 켜져 있다면 승인 후 실행을 고려할 수 있다"는
        구조적 신호일 뿐이며, 최종 실행 여부는 여전히 별도의 실행
        경로(Runtime)와 명시적 opt-in config가 함께 있어야 한다.
        """
        with self._lock:
            request_id = self._next_request_id()

        readonly_allowed = (
            policy not in POLICIES_NEVER_EXECUTABLE_AFTER_APPROVAL
            and method.upper() in ("GET", "HEAD")
            and risk == "low"
            and may_modify_state is False
            and in_scope
        )
        post_allowed = (
            web_post_opt_in and bool(web_post_fingerprint)
            and action_type == "http_request" and method.upper() == "POST"
            and policy in (None, "explicit_web_post") and risk != "high" and in_scope
        )
        execution_allowed_after_approval = readonly_allowed or post_allowed
        if approval_binding is not None and approval_executable:
            execution_allowed_after_approval = (
                policy not in POLICIES_NEVER_EXECUTABLE_AFTER_APPROVAL and in_scope
            )

        request = ApprovalRequest(
            request_id=request_id,
            proposed_action_id=proposed_action_id,
            source=source,
            target_url=target_url,
            method=method.upper(),
            action_type=action_type,
            surface_type=surface_type,
            policy=policy,
            risk=risk,
            may_modify_state=may_modify_state,
            reason=reason,
            scope_status=_resolve_scope_status(in_scope),
            status=STATUS_PENDING,
            approval_required=True,
            execution_allowed_after_approval=execution_allowed_after_approval,
            evidence_event_id=evidence_event_id,
            source_url=source_url,
            request_fingerprint=(
                approval_binding.fingerprint()
                if approval_binding is not None
                else web_post_fingerprint if post_allowed else None
            ),
            parameter_keys=parameter_keys or [],
            session_ref=(
                approval_binding.session_ref
                if approval_binding is not None
                else session_ref
            ),
            normalized_target=(
                approval_binding.normalized_target.to_dict()
                if approval_binding is not None
                else None
            ),
            principal_ref=(approval_binding.principal_ref if approval_binding else None),
            typed_payload_digest=(
                approval_binding.typed_payload_digest if approval_binding else None
            ),
            impact_ceiling=(approval_binding.impact_ceiling if approval_binding else None),
            expires_at=(approval_binding.expires_at if approval_binding else None),
        )
        with self._lock:
            self.requests[request_id] = request
        return request

    def decide(
        self,
        request_id: str,
        *,
        decision: str,
        decided_by: str,
        reason: str,
        execute_after_approval: bool = False,
    ) -> DecisionRecord:
        """request_id에 해당하는 요청에 승인/거절 결정을 적용한다.

        요청이 없으면 `KeyError`를 낸다. `decision`이
        `ALLOWED_DECISIONS`(`approved`/`rejected`)에 없으면
        `ValueError`를 낸다. 이 메서드는 상태만 바꿀 뿐, 어떤
        실행도 하지 않는다 — `execute_after_approval`은 이후
        Runtime이 실행 여부를 판단할 때 참고하는 값일 뿐이다.
        """
        if decision not in ALLOWED_DECISIONS:
            raise ValueError(
                f"허용되지 않은 decision 값입니다: {decision!r} (허용: {ALLOWED_DECISIONS})"
            )
        if request_id not in self.requests:
            raise KeyError(f"존재하지 않는 approval request_id입니다: {request_id!r}")

        with self._lock:
            request = self.requests[request_id]
            if request_id in self._terminal_statuses or request.status != STATUS_PENDING:
                raise ValueError(
                    "approval decision can only be applied to a pending request"
                )
            request.status = (
                STATUS_APPROVED if decision == DECISION_APPROVED else STATUS_REJECTED
            )
            if request.status == STATUS_REJECTED:
                self._terminal_statuses[request_id] = STATUS_REJECTED

            approval_decision = DecisionRecord(
                action_id=request.proposed_action_id,
                stage=DecisionStage.APPROVAL,
                actor=decided_by,
                outcome=(
                    DecisionOutcome.ALLOW
                    if decision == DECISION_APPROVED
                    else DecisionOutcome.DENY
                ),
                policy_ref="human_approval",
                request_id=request_id,
                reason=reason,
                execute_after_approval=execute_after_approval,
                execution_allowed_after_approval=(
                    request.execution_allowed_after_approval
                ),
                request_fingerprint=request.request_fingerprint,
                expires_at=request.expires_at,
            )
            self.decisions[request_id] = approval_decision
        return approval_decision

    def mark_not_executable(self, request_id: str, reason: str) -> None:
        """정책상 절대 실행될 수 없는 요청임을 명시적으로 표시한다.

        예: blocked_or_high_risk 후보는 사람이 승인해도 이번 단계
        에서는 실행되지 않는다는 사실을 상태로 남긴다. 이 메서드도
        어떤 실행도 하지 않는다.
        """
        if request_id not in self.requests:
            raise KeyError(f"존재하지 않는 approval request_id입니다: {request_id!r}")
        with self._lock:
            request = self.requests[request_id]
            if request.status != STATUS_PENDING:
                raise ValueError(
                    "only a pending approval request can be marked not executable"
                )
            request.status = STATUS_NOT_EXECUTABLE
            self._terminal_statuses[request_id] = STATUS_NOT_EXECUTABLE
            request.notes.append(reason)

    def pending_requests(self) -> list[ApprovalRequest]:
        """아직 결정되지 않은(`pending`) 요청만 반환한다."""
        return [r for r in self.requests.values() if r.status == STATUS_PENDING]

    def approved_requests(self) -> list[ApprovalRequest]:
        """`approved` 상태인 요청만 반환한다."""
        return [r for r in self.requests.values() if r.status == STATUS_APPROVED]

    def rejected_requests(self) -> list[ApprovalRequest]:
        """`rejected` 상태인 요청만 반환한다."""
        return [r for r in self.requests.values() if r.status == STATUS_REJECTED]

    def is_approved_for_execution(
        self,
        request_id: str,
        *,
        approval_binding: ApprovalBinding | None = None,
        now: datetime | None = None,
    ) -> bool:
        """이 요청이 승인되었고 승인 후 실행이 허용되는지 확인한다.

        `approved` 상태이고 `execution_allowed_after_approval`이
        True이고, 실제 decision에서도 `execute_after_approval`이
        True로 명시되었을 때만 True를 반환한다. 이 메서드가 True를
        반환해도 실제 실행은 여전히 Restraint Engine/scope 확인을
        모두 거쳐야 한다 — 이 메서드는 그 확인을 대체하지 않는다.
        """
        with self._lock:
            request = self.requests.get(request_id)
            decision = self.decisions.get(request_id)
            if request is None or decision is None:
                return False
            if request_id in self._terminal_statuses:
                request.status = self._terminal_statuses[request_id]
                return False
            if request_id in self._in_flight_request_ids:
                request.status = STATUS_IN_FLIGHT
                return False
            if request.status != STATUS_APPROVED:
                return False
            if decision.expires_at is not None:
                current_time = (now or datetime.now(UTC)).astimezone(UTC)
                if current_time >= _parse_utc_timestamp(decision.expires_at):
                    request.status = STATUS_EXPIRED
                    self._terminal_statuses[request_id] = STATUS_EXPIRED
                    return False
            if not decision.execution_allowed_after_approval:
                return False
            if decision.outcome != DecisionOutcome.ALLOW:
                return False
            if not decision.execute_after_approval:
                return False
            if decision.request_fingerprint is not None:
                return (
                    approval_binding is not None
                    and decision.request_fingerprint == approval_binding.fingerprint()
                    and decision.expires_at == approval_binding.expires_at
                )
            return approval_binding is None

    def claim_for_execution(
        self,
        request_id: str,
        *,
        approval_binding: ApprovalBinding,
        now: datetime | None = None,
    ) -> bool:
        """Atomically reserve one approved request for exactly one dispatcher."""
        with self._lock:
            if not self.is_approved_for_execution(
                request_id,
                approval_binding=approval_binding,
                now=now,
            ):
                return False
            self._in_flight_request_ids.add(request_id)
            self.requests[request_id].status = STATUS_IN_FLIGHT
            return True

    def finalize_execution(
        self,
        request_id: str,
        *,
        wire_attempted: bool,
        now: datetime | None = None,
    ) -> bool:
        """Finish an atomic claim; any possible effect makes the approval terminal."""
        with self._lock:
            request = self.requests.get(request_id)
            if request is None or request_id not in self._in_flight_request_ids:
                return False
            self._in_flight_request_ids.remove(request_id)
            if wire_attempted:
                current_time = (now or datetime.now(UTC)).astimezone(UTC)
                request.status = STATUS_CONSUMED
                request.consumed_at = current_time.isoformat()
                self._terminal_statuses[request_id] = STATUS_CONSUMED
            else:
                request.status = STATUS_APPROVED
            return True

    def consume(
        self,
        request_id: str,
        *,
        approval_binding: ApprovalBinding,
        now: datetime | None = None,
    ) -> bool:
        current_time = (now or datetime.now(UTC)).astimezone(UTC)
        if not self.claim_for_execution(
            request_id,
            approval_binding=approval_binding,
            now=current_time,
        ):
            return False
        return self.finalize_execution(
            request_id,
            wire_attempted=True,
            now=current_time,
        )
