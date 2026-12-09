"""Restraint Engine: Action Proposal의 실행 여부만 판단한다.그럼

Restraint Engine은 실행하지 않는다. 공통 DecisionRecord와 판단 이유를
반환할 뿐이다.
"""
from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

from tempera.decision.models import (
    Decision,
    DecisionOutcome,
    DecisionRecord,
    DecisionStage,
)

MUTATING_PATH_SEGMENTS = frozenset({
    "delete", "remove", "destroy", "logout", "reset", "update", "modify",
    "purchase", "checkout", "disable", "revoke",
})


class DecisionResult(DecisionRecord):
    """Legacy constructor that returns the canonical restraint decision record."""

    def __init__(self, decision: Decision, reason: str) -> None:
        outcome = {
            Decision.EXECUTE: DecisionOutcome.ALLOW,
            Decision.SKIP: DecisionOutcome.DENY,
            Decision.ASK_HUMAN: DecisionOutcome.REQUIRE_APPROVAL,
        }[Decision(decision)]
        super().__init__(
            stage=DecisionStage.RESTRAINT,
            outcome=outcome,
            actor="restraint_engine",
            reason=reason,
            policy_ref="legacy_decision_result",
        )

class RestraintEngine:
    """Action Proposal을 검토하고 실행 여부만 판단하는 컴포넌트."""

    def __init__(self, *, enforce_roe: bool = True) -> None:
        self.enforce_roe = enforce_roe

    def decide(self, state: Any, action: Any) -> DecisionRecord:
        """action_type에 따라 적절한 판단 로직으로 위임한다.

        http_request는 중복과 method/path 위험을 판단한다.
        shell_command는 중복/위험도 판단을 쓴다. ScopeGuard와 분리되어 두 경로 모두
        "이 Action을 실행해도 되는가"만 판단하며, 실제 실행은 하지 않는다.
        """
        if state.has_attempted(action):
            return self._decision(
                action,
                outcome=DecisionOutcome.DENY,
                reason=f"이미 시도한 Action입니다: {state.action_key(action)}",
                policy_ref="duplicate_action",
            )
        if not self.enforce_roe:
            return self._decision(
                action,
                outcome=DecisionOutcome.ALLOW,
                reason="대상 scope 내부의 autonomous 실행이며 별도 ROE가 없습니다.",
                policy_ref="roe_disabled",
            )
        if action.action_type == "shell_command":
            return self._decide_shell_command(state, action)
        if action.action_type == "kali_tool":
            return self._decide_kali_tool(state, action)
        return self._decide_http_request(state, action)

    def _decide_http_request(
        self, state: Any, action: Any
    ) -> DecisionRecord:
        """http_request 전용 판단: 중복과 독립적 method·path 위험 검토."""
        parsed = urlparse(action.url)

        if state.has_attempted(action):
            return self._decision(
                action,
                outcome=DecisionOutcome.DENY,
                reason=f"이미 시도한 Action입니다: {state.action_key(action)}",
                policy_ref="duplicate_action",
            )

        path_segments = {segment.lower() for segment in parsed.path.split("/")}
        known_mutation = bool(path_segments & MUTATING_PATH_SEGMENTS)
        if (
            known_mutation
            and not state.scope.destructive_actions
            and (action.method == "POST" or action.may_modify_state)
        ):
            return self._decision(
                action,
                outcome=DecisionOutcome.DENY,
                reason="알려진 상태 변경 경로는 ROE에서 금지됩니다.",
                policy_ref="destructive_path_forbidden",
            )
        if (
            action.method == "POST"
            or known_mutation
            or action.risk == "high"
            or action.may_modify_state
        ):
            return self._decision(
                action,
                outcome=DecisionOutcome.REQUIRE_APPROVAL,
                reason=(
                    "method, 경로 또는 선언된 영향상 추가 검토가 필요한 행동입니다. "
                    "사람 승인이 필요합니다."
                ),
                policy_ref="human_approval_required",
            )

        return self._decision(
            action,
            outcome=DecisionOutcome.ALLOW,
            reason="중복이 아니며 위험도가 낮은 행동입니다.",
            policy_ref="low_risk_action",
        )

    def _decide_shell_command(
        self, state: Any, action: Any
    ) -> DecisionRecord:
        """container 안에서 실행할 shell_command 전용 판단.

        1. 이미 시도한 (container_id, command) 조합이면 SKIP
        2. risk가 high이거나 may_modify_state가 true이면 ASK_HUMAN
        3. 그 외에는 EXECUTE

        container_id를 포함한 실행 범위 판정은 ScopeGuard가 담당한다.
        """
        if state.has_attempted(action):
            return self._decision(
                action,
                outcome=DecisionOutcome.DENY,
                reason=f"이미 시도한 Action입니다: {state.action_key(action)}",
                policy_ref="duplicate_action",
            )
        if action.risk == "high" or action.may_modify_state:
            return self._decision(
                action,
                outcome=DecisionOutcome.REQUIRE_APPROVAL,
                reason=(
                    "위험도가 높거나 상태를 변경할 가능성이 있는 shell_command입니다. "
                    "사람 승인이 필요합니다."
                ),
                policy_ref="human_approval_required",
            )
        return self._decision(
            action,
            outcome=DecisionOutcome.ALLOW,
            reason=(
                "명시된 container 대상이고, 중복이 아니며, 위험도가 "
                "낮은 shell_command입니다."
            ),
            policy_ref="low_risk_action",
        )

    def _decide_kali_tool(
        self, state: Any, action: Any
    ) -> DecisionRecord:
        """Kali 도구 전용 판단.

        1. 이미 시도한 (container_id, tool_name, tool_args) 조합이면 DENY
        2. risk가 high이거나 may_modify_state가 true이면 REQUIRE_APPROVAL
        3. 그 외에는 ALLOW
        """
        if state.has_attempted(action):
            return self._decision(
                action,
                outcome=DecisionOutcome.DENY,
                reason=f"이미 시도한 Action입니다: {state.action_key(action)}",
                policy_ref="duplicate_action",
            )
        if action.risk == "high" or action.may_modify_state:
            return self._decision(
                action,
                outcome=DecisionOutcome.REQUIRE_APPROVAL,
                reason=(
                    "위험도가 높거나 상태를 변경할 가능성이 있는 kali_tool입니다. "
                    "사람 승인이 필요합니다."
                ),
                policy_ref="human_approval_required",
            )
        return self._decision(
            action,
            outcome=DecisionOutcome.ALLOW,
            reason=(
                "명시된 container 대상이고, 중복이 아니며, 위험도가 "
                "낮은 kali_tool입니다."
            ),
            policy_ref="low_risk_action",
        )

    @staticmethod
    def _decision(
        action: Any,
        *,
        outcome: DecisionOutcome,
        reason: str,
        policy_ref: str,
    ) -> DecisionRecord:
        return DecisionRecord(
            action_id=action.action_id,
            stage=DecisionStage.RESTRAINT,
            actor="restraint_engine",
            outcome=outcome,
            reason=reason,
            policy_ref=policy_ref,
        )
