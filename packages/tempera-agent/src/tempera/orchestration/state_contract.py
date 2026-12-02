"""Versioned boundary between persisted task state and lifecycle decisions.

Console input is already normalized into the Agent config before it reaches the
TaskStore.  This contract therefore validates only the small, canonical state
surface needed by the orchestrator.  Additional product fields are preserved;
missing safety-critical meaning is never guessed by a model.
"""
from __future__ import annotations

from collections.abc import Mapping


class OrchestratorStateError(ValueError):
    def __init__(self, errors: list[str]):
        self.errors = tuple(errors)
        super().__init__("; ".join(errors))


class OrchestratorStateContract:
    CURRENT_VERSION = "1"
    SUPPORTED_VERSIONS = frozenset({CURRENT_VERSION})
    _TASK_STATES = frozenset({"created", "paused", "done", "failed", "timeout"})

    @staticmethod
    def _object_list(value, field: str, errors: list[str]) -> list[dict]:
        if not isinstance(value, (list, tuple)):
            errors.append(f"{field} must be a list")
            return []
        if any(not isinstance(item, Mapping) for item in value):
            errors.append(f"{field} entries must be objects")
            return []
        return [dict(item) for item in value]

    def normalize(self, state: Mapping) -> dict:
        """Return a validated copy while retaining unknown extension fields.

        A missing version is accepted as the pre-versioned v1 contract.  The
        only compatibility derivation is ``open_goal_ids`` from canonical goal
        rows, because both values are already produced by TaskStore rather than
        supplied by an untrusted caller.
        """
        if not isinstance(state, Mapping):
            raise OrchestratorStateError(["state must be an object"])
        normalized = dict(state)
        version = str(normalized.get("orchestration_schema_version") or self.CURRENT_VERSION)
        if version not in self.SUPPORTED_VERSIONS:
            raise OrchestratorStateError([f"unsupported orchestration_schema_version: {version}"])
        normalized["orchestration_schema_version"] = version

        errors: list[str] = []
        status = normalized.get("status")
        if status not in self._TASK_STATES:
            errors.append("status is missing or unsupported")
        for field in ("bootstrapped", "queued"):
            if normalized.get(field) not in (0, 1, False, True):
                errors.append(f"{field} must be a boolean")

        goals = normalized.get("goals")
        if "open_goal_ids" not in normalized:
            if isinstance(goals, (list, tuple)) and all(isinstance(item, Mapping) for item in goals):
                normalized["open_goal_ids"] = [item.get("id") for item in goals if item.get("state") == "open"]
            else:
                errors.append("open_goal_ids is missing and cannot be derived from goals")
        elif not isinstance(normalized["open_goal_ids"], (list, tuple)):
            errors.append("open_goal_ids must be a list")
        else:
            normalized["open_goal_ids"] = list(normalized["open_goal_ids"])

        # Objectives and feedback are optional for legacy Runs, but the intent
        # list is an execution-critical TaskStore projection and must exist.
        normalized["objectives"] = self._object_list(
            normalized.get("objectives", []), "objectives", errors)
        normalized["verification_feedback"] = self._object_list(
            normalized.get("verification_feedback", []), "verification_feedback", errors)
        if "intents" not in normalized:
            errors.append("intents is missing")
            normalized["intents"] = []
        else:
            normalized["intents"] = self._object_list(normalized["intents"], "intents", errors)

        if errors:
            raise OrchestratorStateError(errors)
        return normalized


__all__ = ["OrchestratorStateContract", "OrchestratorStateError"]
