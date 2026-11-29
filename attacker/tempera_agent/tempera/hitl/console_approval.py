"""콘솔 기반 Human-in-the-Loop 승인 컴포넌트.

ASK_HUMAN 판단이 나온 Action Proposal을 사람에게 보여주고 승인 여부를 받는다.

HITL Approval Workflow(프로젝트 지정 용어): `ask_approval_request()`는
기존 `ask()`(즉시 실행 여부 승인)와 별개로, `ApprovalRequest`(아직
실행되지 않은 감사 대상 승인 요청)에 대한 승인/거절만 콘솔로 받는다.
이 메서드도 실행하지 않는다 — 승인/거절 여부와 그 이유만 반환한다.
"""
from __future__ import annotations

from collections.abc import Callable

from tempera.evidence.redaction import redact_text, redact_url
from tempera.hitl.approval_workflow import ApprovalRequest
from tempera.state.agent_state import ActionProposal


class ConsoleApproval:
    """콘솔 입력으로 사람의 승인을 받는 HITL 구현체."""

    def __init__(self, secret_provider: Callable[[], tuple[str, ...]] | None = None) -> None:
        self._secret_provider = secret_provider or (lambda: ())

    def ask(self, action: ActionProposal, reason: str) -> bool:
        """Action Proposal과 이유를 출력하고 승인 여부를 입력받는다."""
        print("Action Proposal:")
        known_secrets = self._secret_provider()
        print(f"  {action.method} {redact_url(action.url, known_secrets)}")
        print(f"Reason: {redact_text(reason, known_secrets)}")
        print(f"Risk: {action.risk}")

        answer = input("Approve? [y/N] ").strip().lower()
        return answer == "y"

    def ask_approval_request(self, request: ApprovalRequest) -> tuple[bool, str]:
        """ApprovalRequest 내용을 출력하고 승인/거절 여부와 사유를 입력받는다.

        이 메서드는 실행하지 않는다 — (승인 여부, 사유) 튜플만
        반환한다. 실제 실행은 호출자(PolicyGate)가 별도 안전
        검증(scope/중복/risk 재확인)을 모두 거친 뒤에만 수행한다.
        """
        known_secrets = self._secret_provider()
        print("HITL Approval Request:")
        print(f"  request_id: {request.request_id}")
        print(f"  {request.method} {redact_url(request.target_url, known_secrets)}")
        if request.request_fingerprint:
            print(f"  parameter_keys: {request.parameter_keys} / fingerprint: {request.request_fingerprint}")
            print(f"  session_ref: {request.session_ref}")
        print(f"  surface_type: {request.surface_type} / policy: {request.policy}")
        print(f"  risk: {request.risk} / may_modify_state: {request.may_modify_state}")
        print(f"  reason: {redact_text(request.reason, known_secrets)}")

        answer = input("Approve this request? [y/N] ").strip().lower()
        approved = answer == "y"
        reason = "approved via console" if approved else "rejected via console"
        return approved, reason
