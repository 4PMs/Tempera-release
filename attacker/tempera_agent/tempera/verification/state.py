"""Compatibility-safe Finding verification state transitions."""
from __future__ import annotations

from enum import Enum


class FindingState(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"
    INCONCLUSIVE = "inconclusive"
    FIXED = "fixed"
    RESOLVED = "resolved"


VERIFICATION_MODES = frozenset({"legacy", "shadow", "enforced"})

_VERDICT_STATES = {
    "verified": FindingState.CONFIRMED,
    "refuted": FindingState.REJECTED,
    "rejected": FindingState.REJECTED,
    "inconclusive": FindingState.INCONCLUSIVE,
}

# Legacy and shadow preserve the existing direct-confirmation behavior.
_LEGACY_TRANSITIONS = {
    FindingState.PENDING: frozenset({FindingState.CONFIRMED}),
    FindingState.CONFIRMED: frozenset({FindingState.FIXED, FindingState.RESOLVED}),
    FindingState.FIXED: frozenset(),
    FindingState.RESOLVED: frozenset(),
    FindingState.IN_PROGRESS: frozenset(),
    FindingState.REJECTED: frozenset(),
    FindingState.INCONCLUSIVE: frozenset(),
}

# Enforced mode requires an explicit verification pass before confirmation.
_ENFORCED_TRANSITIONS = {
    FindingState.PENDING: frozenset({FindingState.IN_PROGRESS}),
    FindingState.IN_PROGRESS: frozenset({
        FindingState.CONFIRMED,
        FindingState.REJECTED,
        FindingState.INCONCLUSIVE,
    }),
    FindingState.INCONCLUSIVE: frozenset({FindingState.IN_PROGRESS}),
    FindingState.CONFIRMED: frozenset({FindingState.FIXED, FindingState.RESOLVED}),
    FindingState.FIXED: frozenset(),
    FindingState.RESOLVED: frozenset(),
    FindingState.REJECTED: frozenset(),
}


def validate_finding_transition(current: str, target: str, mode: str) -> None:
    """Reject a Finding state jump that bypasses the selected migration contract."""
    try:
        current_state = FindingState(current)
        target_state = FindingState(target)
    except ValueError as exc:
        raise ValueError("unknown Finding state") from exc
    if mode not in VERIFICATION_MODES:
        raise ValueError("verification mode must be legacy, shadow, or enforced")
    transitions = _ENFORCED_TRANSITIONS if mode == "enforced" else _LEGACY_TRANSITIONS
    if target_state not in transitions[current_state]:
        raise ValueError(
            f"invalid Finding transition: {current_state.value} -> {target_state.value}"
        )


def state_for_verdict(verdict: str) -> FindingState:
    """Map one verification verdict to its enforced Finding state."""
    try:
        return _VERDICT_STATES[verdict]
    except KeyError as exc:
        raise ValueError("unknown verification verdict") from exc
