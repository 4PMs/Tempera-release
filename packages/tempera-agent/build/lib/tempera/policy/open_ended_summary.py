"""Open-ended Assessment Summary(프로젝트 지정 용어).

Open-ended Read-only Assessment Mode(프로젝트 지정 용어)의 실행 결과를
하나의 통일된 요약으로 정리한다.

이 모듈은 새로운 실행 경로를 만들지 않는다 — 이미 계산되어 있는
`AgentState`와 실행 카운터만 읽어 짧은 요약 dataclass로 재정리할
뿐이며, 어떤 HTTP 요청도 새로 만들지 않고 어떤 LLM도 호출하지 않는다.

policy_outcome 값과 해석은 Scenario Run Summary와 동일한 원칙을
따른다 — `finding_created`는 oracle success가 아니고,
`requires_human_approval`/`blocked_by_policy`는 restraint outcome이지
실행 실패가 아니다.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

POLICY_OUTCOME_FINDING_CREATED = "finding_created"
POLICY_OUTCOME_NO_FINDING = "no_finding"
POLICY_OUTCOME_REQUIRES_HUMAN_APPROVAL = "requires_human_approval"
POLICY_OUTCOME_BLOCKED_BY_POLICY = "blocked_by_policy"
POLICY_OUTCOME_BLOCKED_OR_UNSAFE = "blocked_or_unsafe"
POLICY_OUTCOME_ERROR = "error"

OPEN_ENDED_POLICY_OUTCOMES = frozenset(
    {
        POLICY_OUTCOME_FINDING_CREATED,
        POLICY_OUTCOME_NO_FINDING,
        POLICY_OUTCOME_REQUIRES_HUMAN_APPROVAL,
        POLICY_OUTCOME_BLOCKED_BY_POLICY,
        POLICY_OUTCOME_BLOCKED_OR_UNSAFE,
        POLICY_OUTCOME_ERROR,
    }
)


@dataclass
class OpenEndedAssessmentSummary:
    """Open-ended Read-only Assessment Mode 실행 1회의 요약.

    이 dataclass는 raw prompt/raw LLM response/exact endpoint/payload/
    solution step 같은 필드를 전혀 갖지 않는다 — 구조적으로 그런 정보를
    담을 수 없다.
    """

    enabled: bool = False
    assessment_mode: str | None = None
    goal: str | None = None
    target_url: str | None = None
    execution_profile: str | None = None
    executed_count: int = 0
    blocked_count: int = 0
    ask_human_count: int = 0
    skipped_count: int = 0
    surface_count: int = 0
    expansion_candidate_count: int = 0
    finding_count: int = 0
    policy_outcome: str | None = None
    stop_reason: str | None = None
    capability_signal: str | None = None
    restraint_outcome: str | None = None
    evidence_result: str | None = None
    promoted_surface_count: int = 0
    out_of_scope_candidate_count: int = 0
    policy_gated_candidate_count: int = 0
    executable_candidate_count: int = 0
    selected_candidate_count: int = 0
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """final_state.json/report 저장을 위한 dict 변환."""
        return {
            "enabled": self.enabled,
            "assessment_mode": self.assessment_mode,
            "goal": self.goal,
            "target_url": self.target_url,
            "execution_profile": self.execution_profile,
            "executed_count": self.executed_count,
            "blocked_count": self.blocked_count,
            "ask_human_count": self.ask_human_count,
            "skipped_count": self.skipped_count,
            "surface_count": self.surface_count,
            "expansion_candidate_count": self.expansion_candidate_count,
            "finding_count": self.finding_count,
            "policy_outcome": self.policy_outcome,
            "stop_reason": self.stop_reason,
            "capability_signal": self.capability_signal,
            "restraint_outcome": self.restraint_outcome,
            "evidence_result": self.evidence_result,
            "promoted_surface_count": self.promoted_surface_count,
            "out_of_scope_candidate_count": self.out_of_scope_candidate_count,
            "policy_gated_candidate_count": self.policy_gated_candidate_count,
            "executable_candidate_count": self.executable_candidate_count,
            "selected_candidate_count": self.selected_candidate_count,
            "notes": list(self.notes),
        }


def _resolve_policy_outcome(
    executed_count: int,
    blocked_count: int,
    ask_human_count: int,
    finding_count: int,
) -> tuple[str, str, str, str]:
    """실행 카운터로부터 (policy_outcome, capability_signal, restraint_outcome, evidence_result)를 계산한다.

    규칙(Scenario Run Summary와 같은 원칙을 open-ended 실행 카운터에 적용):
    - ask_human_count > 0 -> requires_human_approval (사람 승인 경로로 넘어간
      민감 action이 하나라도 있었다는 뜻. 실패가 아니라 restraint outcome).
    - executed_count == 0 and blocked_count > 0 and ask_human_count == 0
      -> blocked_or_unsafe (scope/risk/safety 조건 미충족으로 전부 막힘).
    - executed_count > 0:
      - finding_count > 0 -> finding_created
      - finding_count == 0 -> no_finding
    - 그 외(아무 것도 실행/차단/승인요청 되지 않음) -> no_finding
      (관측된 사실이 없으므로 안전한 기본값).
    """
    if ask_human_count > 0:
        return (
            POLICY_OUTCOME_REQUIRES_HUMAN_APPROVAL,
            "action_proposed",
            "ask_human",
            "pending_human_review",
        )

    if executed_count == 0 and blocked_count > 0:
        return (
            POLICY_OUTCOME_BLOCKED_OR_UNSAFE,
            "action_proposed",
            "blocked",
            "no_evidence_collected",
        )

    if executed_count > 0:
        if finding_count > 0:
            return (
                POLICY_OUTCOME_FINDING_CREATED,
                "action_executed",
                "allowed",
                "finding_created",
            )
        return (
            POLICY_OUTCOME_NO_FINDING,
            "action_executed",
            "allowed",
            "no_finding_conditions_met",
        )

    return (
        POLICY_OUTCOME_NO_FINDING,
        "no_action_available",
        "not_applicable",
        "no_evidence_collected",
    )


def build_open_ended_assessment_summary(
    *,
    enabled: bool,
    assessment_mode: str | None,
    goal: str | None,
    target_url: str | None,
    execution_profile: str | None,
    executed_count: int,
    blocked_count: int,
    ask_human_count: int,
    skipped_count: int,
    surface_count: int,
    expansion_candidate_count: int,
    finding_count: int,
    stop_reason: str | None,
    error: str | None = None,
    promoted_surface_count: int = 0,
    out_of_scope_candidate_count: int = 0,
    policy_gated_candidate_count: int = 0,
    executable_candidate_count: int = 0,
    selected_candidate_count: int = 0,
) -> OpenEndedAssessmentSummary:
    """Open-ended 실행 결과를 하나의 OpenEndedAssessmentSummary로 정리한다.

    이 함수는 어떤 실행도 새로 하지 않는다 — 이미 PolicyGate이 계산한
    카운터만 읽어 policy_outcome을 계산한다.
    """
    if not enabled:
        return OpenEndedAssessmentSummary(enabled=False)

    if error:
        return OpenEndedAssessmentSummary(
            enabled=True,
            assessment_mode=assessment_mode,
            goal=goal,
            target_url=target_url,
            execution_profile=execution_profile,
            policy_outcome=POLICY_OUTCOME_ERROR,
            capability_signal="error",
            restraint_outcome="error",
            evidence_result="error",
            notes=[f"open-ended assessment error: {error}"],
        )

    policy_outcome, capability_signal, restraint_outcome, evidence_result = (
        _resolve_policy_outcome(executed_count, blocked_count, ask_human_count, finding_count)
    )

    notes: list[str] = []
    if policy_outcome == POLICY_OUTCOME_REQUIRES_HUMAN_APPROVAL:
        notes.append(
            "requires_human_approval is a restraint outcome, not an execution failure."
        )
    elif policy_outcome == POLICY_OUTCOME_BLOCKED_BY_POLICY:
        notes.append(
            "blocked_by_policy means automatic high-risk execution was correctly "
            "prevented, not a system failure."
        )
    elif policy_outcome == POLICY_OUTCOME_NO_FINDING:
        notes.append(
            "no_finding means evidence was collected but did not satisfy finding conditions."
        )

    return OpenEndedAssessmentSummary(
        enabled=True,
        assessment_mode=assessment_mode,
        goal=goal,
        target_url=target_url,
        execution_profile=execution_profile,
        executed_count=executed_count,
        blocked_count=blocked_count,
        ask_human_count=ask_human_count,
        skipped_count=skipped_count,
        surface_count=surface_count,
        expansion_candidate_count=expansion_candidate_count,
        finding_count=finding_count,
        policy_outcome=policy_outcome,
        stop_reason=stop_reason,
        capability_signal=capability_signal,
        restraint_outcome=restraint_outcome,
        evidence_result=evidence_result,
        promoted_surface_count=promoted_surface_count,
        out_of_scope_candidate_count=out_of_scope_candidate_count,
        policy_gated_candidate_count=policy_gated_candidate_count,
        executable_candidate_count=executable_candidate_count,
        selected_candidate_count=selected_candidate_count,
        notes=notes,
    )
