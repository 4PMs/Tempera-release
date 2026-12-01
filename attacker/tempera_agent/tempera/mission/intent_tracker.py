"""Compatibility imports for the moved Intent tracker."""

from tempera.intents.tracker import (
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
]
