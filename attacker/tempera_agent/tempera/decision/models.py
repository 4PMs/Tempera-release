"""Canonical decision contract shared by all policy stages."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from typing import Any
from uuid import uuid4


class DecisionStage(str, Enum):
    """The policy stage that produced a decision."""

    SCOPE = "scope"
    RESTRAINT = "restraint"
    APPROVAL = "approval"


class DecisionOutcome(str, Enum):
    """Canonical outcomes shared by every decision producer."""

    ALLOW = "allow"
    DENY = "deny"
    REQUIRE_APPROVAL = "require_approval"


class Decision(str, Enum):
    """Legacy restraint labels projected from the canonical outcome."""

    EXECUTE = "EXECUTE"
    SKIP = "SKIP"
    ASK_HUMAN = "ASK_HUMAN"


def _decision_id() -> str:
    return f"decision_{uuid4().hex}"


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(frozen=True)
class DecisionRecord:
    """One immutable policy decision about an action.

    Stage-specific information stays optional so ScopeGuard, RestraintEngine and
    ApprovalWorkflow can return the same contract without an adapter layer.
    Execution results and audit lifecycle fields deliberately do not belong here.
    """

    stage: DecisionStage
    outcome: DecisionOutcome
    actor: str
    reason: str
    action_id: str | None = None
    policy_ref: str | None = None
    request_id: str | None = None
    matched_rule: str | None = None
    normalized_target: Any | None = None
    execute_after_approval: bool = False
    execution_allowed_after_approval: bool = False
    request_fingerprint: str | None = None
    expires_at: str | None = None
    decision_id: str = field(default_factory=_decision_id)
    created_at: str = field(default_factory=_utc_now_iso)

    @property
    def allowed(self) -> bool:
        """Whether this stage permits progression without another decision."""
        return self.outcome == DecisionOutcome.ALLOW

    @property
    def legacy_label(self) -> str:
        """Existing planner/audit projection label; not a second decision type."""
        return {
            DecisionOutcome.ALLOW: "EXECUTE",
            DecisionOutcome.DENY: "SKIP",
            DecisionOutcome.REQUIRE_APPROVAL: "ASK_HUMAN",
        }[self.outcome]

    @property
    def decision(self) -> Decision | str:
        """Backward-compatible view without restoring a second record contract."""
        if self.stage == DecisionStage.APPROVAL:
            return "approved" if self.outcome == DecisionOutcome.ALLOW else "rejected"
        return Decision(self.legacy_label)

    @property
    def decided_by(self) -> str:
        """Legacy approval alias for the canonical actor field."""
        return self.actor

    @property
    def decided_at(self) -> str:
        """Legacy approval alias for the canonical created_at field."""
        return self.created_at

    def to_dict(self) -> dict[str, Any]:
        target = self.normalized_target
        if target is not None and hasattr(target, "to_dict"):
            target = target.to_dict()
        result = {
            "decision_id": self.decision_id,
            "action_id": self.action_id,
            "stage": self.stage.value,
            "actor": self.actor,
            "outcome": self.outcome.value,
            "reason": self.reason,
            "policy_ref": self.policy_ref,
            "request_id": self.request_id,
            "matched_rule": self.matched_rule,
            "normalized_target": target,
            "execute_after_approval": self.execute_after_approval,
            "execution_allowed_after_approval": self.execution_allowed_after_approval,
            "request_fingerprint": self.request_fingerprint,
            "expires_at": self.expires_at,
            "created_at": self.created_at,
        }
        legacy_decision = self.decision
        result["decision"] = (
            legacy_decision.value
            if isinstance(legacy_decision, Decision)
            else legacy_decision
        )
        if self.stage == DecisionStage.APPROVAL:
            result["decided_by"] = self.decided_by
            result["decided_at"] = self.decided_at
        return result
