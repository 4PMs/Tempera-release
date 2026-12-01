"""Safe-proof candidate selection without target execution.

The caller supplies the existing ActionBoundary authorization function. This
engine only selects a policy-approved candidate and preserves the boundary's
deny/approval result.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from tempera.decision.models import DecisionOutcome, DecisionRecord
from tempera.restraint.impact_policy import ImpactPolicy
from tempera.verification.contracts import (
    ObservedTestImpact, PotentialImpact, VerificationLevel,
)


@dataclass(frozen=True)
class SafeProofResult:
    purpose: str
    original_action: str
    status: str  # selected | requires_approval | unavailable
    selected_action: Any | None = None
    policy_decision: str | None = None
    reason: str = ""
    observed_test_impact: ObservedTestImpact = ObservedTestImpact.UNKNOWN
    potential_impact: PotentialImpact = PotentialImpact.UNKNOWN
    evidence_refs: tuple[str, ...] = ()
    verification_level: VerificationLevel = VerificationLevel.NONE
    limitations: tuple[str, ...] = ()


class SafeProofEngine:
    """Choose only pre-approved, boundary-authorized proof alternatives."""

    def __init__(self, policy: ImpactPolicy | None):
        self.policy = policy

    def select(
        self,
        *,
        purpose: str,
        original_action: str,
        candidates: tuple[Any, ...],
        authorize: Callable[[Any], DecisionRecord],
    ) -> SafeProofResult:
        if not purpose.strip():
            raise ValueError("safe proof purpose is required")
        if self.policy is None:
            return SafeProofResult(
                purpose, original_action, "unavailable",
                reason="no approved impact policy is bound to the Run",
                limitations=("alternative proof cannot be selected without an approved policy",),
            )
        for candidate in candidates:
            if not self.policy.allows_safe_proof(candidate, purpose):
                continue
            decision = authorize(candidate)
            if decision.outcome is DecisionOutcome.ALLOW:
                return SafeProofResult(
                    purpose, original_action, "selected", candidate,
                    decision.outcome.value,
                    "approved candidate passed the existing ActionBoundary policy",
                    limitations=("selection does not prove exploitability or impact",),
                )
            if decision.outcome is DecisionOutcome.REQUIRE_APPROVAL:
                return SafeProofResult(
                    purpose, original_action, "requires_approval", candidate,
                    decision.outcome.value,
                    decision.reason,
                    limitations=("the existing HITL/AITL approval path must decide before execution",),
                )
        return SafeProofResult(
            purpose, original_action, "unavailable",
            reason="no approved candidate passed the existing ActionBoundary policy",
            limitations=("original proof remains policy-limited or unconfirmed",),
        )
