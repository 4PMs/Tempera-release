"""Legacy runtime name for the offline mission adapter."""

from tempera.mission.intent_coordinator import Intent, IntentCoordinator

MissionRuntime = IntentCoordinator

__all__ = ["Intent", "IntentCoordinator", "MissionRuntime"]
