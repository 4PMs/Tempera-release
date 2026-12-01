"""Proposal Review Pipeline(프로젝트 지정 용어).

Surface-to-Action Proposal(프로젝트 지정 용어)이 만든 후보 ActionProposal
목록을 실제로 실행하기 전에, 현재 AgentState의 Scope와 Restraint Engine을
순서대로 적용해 EXECUTE/SKIP/ASK_HUMAN 중 어떤 판단을 받을지 구조화한다.

이 모듈은 실제로 아무 것도 실행하지 않는다. ExecutorRouter나 HttpExecutor를
호출하지 않으며, PolicyGate/Planner의 실행 흐름과도 독립적이다.
Restraint Engine(프로젝트 지정 용어)의 public method(`decide`)만 사용하고,
private 구현에는 의존하지 않는다.

decision 값의 의미:
- "EXECUTE": Restraint Engine이 실행을 막을 이유가 없다고 판단한
  "실행 가능 후보"라는 뜻이다. 이 모듈이 실제로 실행한다는 뜻이 아니다.
- "SKIP": Scope를 벗어났거나 이미 시도한 Action(duplicate)이라
  실행되지 않을 후보라는 뜻이다.
- "ASK_HUMAN": 위험도가 높거나 상태를 변경할 가능성이 있어 HITL 승인이
  필요한 후보라는 뜻이다.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from tempera.decision.models import DecisionOutcome, DecisionRecord
from tempera.restraint.restraint_engine import RestraintEngine
from tempera.scope.scope_guard import ScopeGuard
from tempera.state.agent_state import ActionProposal, AgentState


@dataclass
class ReviewedActionProposal:
    """ActionProposal 하나를 Restraint Engine(프로젝트 지정 용어)으로
    사전 검토한 결과.

    이 dataclass 자체는 아무 것도 실행하지 않는다. Restraint Engine의
    판단 결과를 사람이 읽기 쉬운 형태로 구조화해 보관할 뿐이다.
    """

    action: ActionProposal
    decision: str
    reason: str
    requires_human_approval: bool
    duplicate: bool
    risk: str
    decision_records: tuple[DecisionRecord, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Report/디버그 출력을 위한 dict 변환."""
        return {
            "action": self.action.to_dict(),
            "decision": self.decision,
            "reason": self.reason,
            "requires_human_approval": self.requires_human_approval,
            "duplicate": self.duplicate,
            "risk": self.risk,
            "decision_ids": [record.decision_id for record in self.decision_records],
        }


def review_action_proposal(
    state: AgentState,
    action: ActionProposal,
    restraint_engine: RestraintEngine | None = None,
    scope_guard: ScopeGuard | None = None,
) -> ReviewedActionProposal:
    """ActionProposal 하나를 공통 schema/policy 경로로 검토한다.

    실제로 Action을 실행하지 않는다. ActionProposal schema와 ScopeGuard를
    먼저 통과한 뒤, `restraint_engine`의 public `decide(state, action)`으로
    중복/위험도 policy를 검토한다.
    """
    action.validate()
    guard = scope_guard if scope_guard is not None else ScopeGuard()
    scope_result = guard.evaluate(state.scope, action)
    if not scope_result.allowed:
        return ReviewedActionProposal(
            action=action,
            decision="SKIP",
            reason=scope_result.reason,
            requires_human_approval=False,
            duplicate=state.has_attempted(action),
            risk=action.risk,
            decision_records=(scope_result,),
        )
    engine = restraint_engine if restraint_engine is not None else RestraintEngine()

    decision_result = engine.decide(state, action)
    decision_value = decision_result.legacy_label

    return ReviewedActionProposal(
        action=action,
        decision=decision_value,
        reason=decision_result.reason,
        requires_human_approval=(
            decision_result.outcome == DecisionOutcome.REQUIRE_APPROVAL
        ),
        duplicate=state.has_attempted(action),
        risk=action.risk,
        decision_records=(scope_result, decision_result),
    )


def review_action_proposals(
    state: AgentState,
    actions: list[ActionProposal],
    restraint_engine: RestraintEngine | None = None,
    scope_guard: ScopeGuard | None = None,
) -> list[ReviewedActionProposal]:
    """여러 후보 ActionProposal을 순서대로 검토한다. 실행하지 않는다."""
    engine = restraint_engine if restraint_engine is not None else RestraintEngine()
    guard = scope_guard if scope_guard is not None else ScopeGuard()
    return [review_action_proposal(state, action, engine, guard) for action in actions]
