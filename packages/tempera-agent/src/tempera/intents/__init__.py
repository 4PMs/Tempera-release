"""Intent contracts and lifecycle tracking."""

from .completion import CompletionJudgement, judge_completion
from .tracker import (
    DEPENDENCY_SATISFIED_STATUSES,
    TERMINAL_INTENT_STATUSES,
    IntentRecord,
    IntentSpec,
    IntentTracker,
)

__all__ = [
    "DEPENDENCY_SATISFIED_STATUSES",
    "TERMINAL_INTENT_STATUSES",
    "IntentRecord",
    "IntentSpec",
    "IntentTracker",
    "CompletionJudgement",
    "judge_completion",
]
