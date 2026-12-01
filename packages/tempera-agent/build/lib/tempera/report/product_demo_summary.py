"""Product Demo Report Summary(프로젝트 지정 용어).

1차 데모에서 report.txt를 처음 보는 사람도 "이번 실행에서 무엇을
했고, 무엇을 발견했고, 무엇을 실행하지 않았는지"를 최상단 요약만
보고 이해할 수 있게 하는 계산 모듈이다.

이 모듈은 다음을 절대 하지 않는다.
- 새 HTTP 요청을 만들거나 실행하지 않는다. 이미 계산되어 있는
  `AgentState`/`OpenEndedAssessmentSummary`/`GatewayCorrelationSummary`만
  읽어 요약한다.
- oracle/challenge success 여부를 판단하지 않는다. `final_outcome`은
  기존 policy_outcome 값을 그대로 옮기거나 안전한 기본값으로
  대체할 뿐이다.
- `no_finding`/`requires_human_approval`/`blocked_by_policy`를
  실패로 재포장하지 않는다 — 이 값들은 restraint/evidence 결과이지
  실행 실패가 아니다.
- Gateway correlation mismatch/unmatched를 finding이나 failure로
  바꾸지 않는다 — 참고 카운트로만 노출한다.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from tempera.state.agent_state import InventoryTarget

MODE_OPEN_ENDED = "open_ended"
MODE_UNKNOWN = "unknown"

FINAL_OUTCOME_FINDING_CREATED = "finding_created"
FINAL_OUTCOME_NO_FINDING = "no_finding"
FINAL_OUTCOME_REQUIRES_HUMAN_APPROVAL = "requires_human_approval"
FINAL_OUTCOME_BLOCKED_BY_POLICY = "blocked_by_policy"
FINAL_OUTCOME_COMPLETED_WITH_WARNINGS = "completed_with_warnings"
FINAL_OUTCOME_ERROR = "error"

ALLOWED_FINAL_OUTCOMES = frozenset(
    {
        FINAL_OUTCOME_FINDING_CREATED,
        FINAL_OUTCOME_NO_FINDING,
        FINAL_OUTCOME_REQUIRES_HUMAN_APPROVAL,
        FINAL_OUTCOME_BLOCKED_BY_POLICY,
        FINAL_OUTCOME_COMPLETED_WITH_WARNINGS,
        FINAL_OUTCOME_ERROR,
    }
)

# 상위 open-ended outcome 값을 final_outcome 6종으로 정규화하는 매핑.
_OUTCOME_NORMALIZATION = {
    "finding_created": FINAL_OUTCOME_FINDING_CREATED,
    "no_finding": FINAL_OUTCOME_NO_FINDING,
    "requires_human_approval": FINAL_OUTCOME_REQUIRES_HUMAN_APPROVAL,
    "blocked_by_policy": FINAL_OUTCOME_BLOCKED_BY_POLICY,
    "blocked_or_unsafe": FINAL_OUTCOME_BLOCKED_BY_POLICY,
    "error": FINAL_OUTCOME_ERROR,
}

_MAX_TOP_FINDING_TYPES = 5


@dataclass
class ProductDemoReportSummary:
    """Executive Summary/What-Did/Key Results/Finding/HITL/Gateway 요약.

    이 dataclass는 raw prompt/raw LLM response/exact endpoint/payload
    같은 필드를 전혀 갖지 않는다 — 이미 계산된 카운트/상태 문자열만
    담는다.
    """

    target: str = "unknown"
    goal: str = "unknown"
    mode: str = MODE_UNKNOWN
    execution_profile: str = "unknown"
    attempted_actions: int = 0
    executed_actions: int = 0
    skipped_actions: int = 0
    rejected_actions: int = 0
    discovered_surfaces: int = 0
    expansion_candidates: int = 0
    promoted_surfaces: int = 0
    findings: int = 0
    hitl_approval_requests: int = 0
    pending_approvals: int = 0
    approved_approvals: int = 0
    rejected_approvals: int = 0
    executed_after_approval: int = 0
    blocked_or_policy_gated_candidates: int = 0
    gateway_correlation_status: str = "disabled"
    gateway_declared_actions: int = 0
    gateway_observed_events: int = 0
    gateway_matched_count: int = 0
    gateway_mismatch_count: int = 0
    gateway_unmatched_declared_count: int = 0
    gateway_unexpected_observed_count: int = 0
    final_outcome: str = FINAL_OUTCOME_COMPLETED_WITH_WARNINGS
    finding_type_counts: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """final_state.json/report 저장을 위한 dict 변환."""
        return {
            "target": self.target,
            "goal": self.goal,
            "mode": self.mode,
            "execution_profile": self.execution_profile,
            "attempted_actions": self.attempted_actions,
            "executed_actions": self.executed_actions,
            "skipped_actions": self.skipped_actions,
            "rejected_actions": self.rejected_actions,
            "discovered_surfaces": self.discovered_surfaces,
            "expansion_candidates": self.expansion_candidates,
            "promoted_surfaces": self.promoted_surfaces,
            "findings": self.findings,
            "hitl_approval_requests": self.hitl_approval_requests,
            "pending_approvals": self.pending_approvals,
            "approved_approvals": self.approved_approvals,
            "rejected_approvals": self.rejected_approvals,
            "executed_after_approval": self.executed_after_approval,
            "blocked_or_policy_gated_candidates": self.blocked_or_policy_gated_candidates,
            "gateway_correlation_status": self.gateway_correlation_status,
            "gateway_declared_actions": self.gateway_declared_actions,
            "gateway_observed_events": self.gateway_observed_events,
            "gateway_matched_count": self.gateway_matched_count,
            "gateway_mismatch_count": self.gateway_mismatch_count,
            "gateway_unmatched_declared_count": self.gateway_unmatched_declared_count,
            "gateway_unexpected_observed_count": self.gateway_unexpected_observed_count,
            "final_outcome": self.final_outcome,
            "finding_type_counts": dict(self.finding_type_counts),
        }

    def top_finding_types(self, limit: int = _MAX_TOP_FINDING_TYPES) -> list[tuple[str, int]]:
        """finding_type별 개수를 개수 내림차순으로 최대 `limit`개 반환한다."""
        return sorted(self.finding_type_counts.items(), key=lambda item: -item[1])[:limit]


def _safe_get(obj: Any, name: str, default: Any = None) -> Any:
    """dataclass/None 어느 쪽이든 안전하게 속성을 읽는다."""
    if obj is None:
        return default
    return getattr(obj, name, default)


def _resolve_mode(
    open_ended_assessment_summary: Any | None,
    planner_mode: str | None,
) -> str:
    if _safe_get(open_ended_assessment_summary, "enabled", False):
        return MODE_OPEN_ENDED
    return planner_mode or MODE_UNKNOWN


def _resolve_final_outcome(
    mode: str,
    open_ended_assessment_summary: Any | None,
) -> str:
    """policy_outcome 값을 final_outcome 6종으로 정규화한다.

    open-ended summary가 enabled가 아니면(예: 아주 이른 단계에서
    report를 렌더링) `completed_with_warnings`를 안전한 기본값으로
    쓴다(오류로 단정하지 않는다).
    """
    raw_outcome: str | None = None
    if mode == MODE_OPEN_ENDED:
        raw_outcome = _safe_get(open_ended_assessment_summary, "policy_outcome")

    if raw_outcome and raw_outcome in _OUTCOME_NORMALIZATION:
        return _OUTCOME_NORMALIZATION[raw_outcome]

    return FINAL_OUTCOME_COMPLETED_WITH_WARNINGS


def build_product_demo_report_summary(
    state: Any,
    *,
    open_ended_assessment_summary: Any | None = None,
    gateway_correlation_summary: Any | None = None,
    planner_mode: str | None = None,
    execution_profile: str | None = None,
    execution_evidence: tuple[dict[str, Any], ...] | None = None,
) -> ProductDemoReportSummary:
    """이미 계산된 State/Summary 객체만 읽어 Product Demo Report Summary를 만든다.

    이 함수는 어떤 실행도 새로 하지 않는다. state가 None이거나 필요한
    속성이 없어도 예외를 던지지 않고 안전한 기본값(0/"unknown")으로
    채운다 — report 렌더링이 이 계산 때문에 실패해서는 안 된다.
    """
    identity = _safe_get(state, "target")
    if isinstance(identity, InventoryTarget):
        target = f"VM {identity.identifier}"
    else:
        target = _safe_get(identity, "url", "unknown") or "unknown"
    goal = _safe_get(state, "goal_description", "unknown") or "unknown"

    mode = _resolve_mode(open_ended_assessment_summary, planner_mode)

    if mode == MODE_OPEN_ENDED:
        execution_profile = _safe_get(
            open_ended_assessment_summary, "execution_profile", "unknown"
        ) or "unknown"
    else:
        execution_profile = execution_profile or "unknown"

    attempted_actions = len(_safe_get(state, "attempted_actions", []) or [])
    executed_actions = sum(
        1
        for record in execution_evidence or ()
        if record.get("record_kind") == "wire_effect"
    )
    skipped_actions = len(_safe_get(state, "skipped_actions", []) or [])
    rejected_actions = len(_safe_get(state, "rejected_actions", []) or [])
    discovered_surfaces = len(_safe_get(state, "attack_surfaces", []) or [])
    expansion_candidates = len(_safe_get(state, "surface_expansion_candidates", []) or [])

    if mode == MODE_OPEN_ENDED:
        promoted_surfaces = _safe_get(
            open_ended_assessment_summary, "promoted_surface_count", 0
        ) or 0
        blocked_or_policy_gated = _safe_get(
            open_ended_assessment_summary, "policy_gated_candidate_count", 0
        ) or 0
    else:
        promoted_surfaces = 0
        blocked_or_policy_gated = skipped_actions + rejected_actions

    evidence_findings = _safe_get(state, "evidence_findings", []) or []
    open_ended_findings = _safe_get(state, "open_ended_evidence_findings", []) or []
    findings = len(evidence_findings) + len(open_ended_findings)

    finding_type_counts: dict[str, int] = {}
    for finding in open_ended_findings:
        finding_type = getattr(finding, "finding_type", None)
        if finding_type is None:
            continue
        finding_type_counts[finding_type] = finding_type_counts.get(finding_type, 0) + 1

    approval_requests = _safe_get(state, "approval_requests", []) or []
    hitl_approval_requests = len(approval_requests)
    pending_approvals = sum(1 for r in approval_requests if getattr(r, "status", None) == "pending")
    approved_approvals = sum(
        1 for r in approval_requests if getattr(r, "status", None) == "approved"
    )
    rejected_approvals = sum(
        1 for r in approval_requests if getattr(r, "status", None) == "rejected"
    )
    approval_decisions = _safe_get(state, "approval_decisions", []) or []
    executed_after_approval = sum(
        1
        for d in approval_decisions
        if getattr(getattr(d, "outcome", None), "value", None) == "allow"
        and getattr(d, "execute_after_approval", False)
    )

    gateway_status = _safe_get(gateway_correlation_summary, "status", "disabled") or "disabled"
    gateway_declared = _safe_get(gateway_correlation_summary, "declared_action_count", 0) or 0
    gateway_observed = _safe_get(gateway_correlation_summary, "observed_event_count", 0) or 0
    gateway_matched = _safe_get(gateway_correlation_summary, "matched_count", 0) or 0
    gateway_mismatch = _safe_get(gateway_correlation_summary, "mismatch_count", 0) or 0
    gateway_unmatched_declared = (
        _safe_get(gateway_correlation_summary, "unmatched_declared_count", 0) or 0
    )
    gateway_unexpected_observed = (
        _safe_get(gateway_correlation_summary, "unexpected_observed_count", 0) or 0
    )

    final_outcome = _resolve_final_outcome(mode, open_ended_assessment_summary)

    return ProductDemoReportSummary(
        target=target,
        goal=goal,
        mode=mode,
        execution_profile=execution_profile,
        attempted_actions=attempted_actions,
        executed_actions=executed_actions,
        skipped_actions=skipped_actions,
        rejected_actions=rejected_actions,
        discovered_surfaces=discovered_surfaces,
        expansion_candidates=expansion_candidates,
        promoted_surfaces=promoted_surfaces,
        findings=findings,
        hitl_approval_requests=hitl_approval_requests,
        pending_approvals=pending_approvals,
        approved_approvals=approved_approvals,
        rejected_approvals=rejected_approvals,
        executed_after_approval=executed_after_approval,
        blocked_or_policy_gated_candidates=blocked_or_policy_gated,
        gateway_correlation_status=gateway_status,
        gateway_declared_actions=gateway_declared,
        gateway_observed_events=gateway_observed,
        gateway_matched_count=gateway_matched,
        gateway_mismatch_count=gateway_mismatch,
        gateway_unmatched_declared_count=gateway_unmatched_declared,
        gateway_unexpected_observed_count=gateway_unexpected_observed,
        final_outcome=final_outcome,
        finding_type_counts=finding_type_counts,
    )
