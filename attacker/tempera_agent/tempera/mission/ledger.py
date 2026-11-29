"""Compatibility imports for the former mission ledger module."""

from tempera.mission.intent_tracker import IntentSpec, IntentTracker

IntentLedger = IntentTracker

__all__ = ["IntentLedger", "IntentSpec", "IntentTracker"]