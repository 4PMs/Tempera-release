"""Normalize declared local mission jobs once, in source order."""

from __future__ import annotations

from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter


@dataclass(frozen=True)
class Intent:
    intent_id: str
    objective: str
    priority: int = 0
    depends_on: tuple[str, ...] = ()
    max_action_steps: int | None = None
    review_kind: str | None = None


@dataclass(frozen=True)
class NormalizedMission:
    intents: tuple[Intent, ...]
    max_workers: int


def parse_mission(raw: dict) -> NormalizedMission:
    if not isinstance(raw, dict):
        raise ValueError("mission must be a mapping")  # noqa: TRY004 - config schema error
    max_workers = raw.get("max_workers", 2)
    if (
        isinstance(max_workers, bool)
        or not isinstance(max_workers, int)
        or not 1 <= max_workers <= 16
    ):
        raise ValueError("mission.max_workers must be an integer from 1 to 16")
    raw_intents = raw.get("intents")
    auto_decompose = raw.get("auto_decompose", False)
    if not isinstance(auto_decompose, bool):
        raise ValueError("mission.auto_decompose must be a boolean")  # noqa: TRY004 - config schema error
    if auto_decompose:
        raise ValueError(
            "mission.auto_decompose is unsupported; supply explicit intents"
        )
    if not isinstance(raw_intents, list) or not raw_intents:
        raise ValueError("mission.intents must be a nonempty list")
    seen: set[str] = set()
    intents = []
    for item in raw_intents:
        if not isinstance(item, dict) or set(item) - {
            "id",
            "objective",
            "priority",
            "depends_on",
            "max_action_steps",
            "review_kind",
        }:
            raise ValueError(
                "intent fields must be id, objective, priority, depends_on, max_action_steps"
            )
        intent_id, objective, priority = (
            item.get("id"),
            item.get("objective"),
            item.get("priority", 0),
        )
        depends_on = item.get("depends_on", [])
        max_action_steps = item.get("max_action_steps")
        if not isinstance(intent_id, str) or not intent_id.strip() or intent_id in seen:
            raise ValueError("intent ids must be distinct nonempty strings")
        if not isinstance(objective, str) or not objective.strip():
            raise ValueError("intent objective must be a nonempty string")
        if isinstance(priority, bool) or not isinstance(priority, int):
            raise ValueError("intent priority must be an integer")  # noqa: TRY004 - config schema error
        if max_action_steps is not None and (
            isinstance(max_action_steps, bool)
            or not isinstance(max_action_steps, int)
            or max_action_steps < 1
        ):
            raise ValueError(
                "intent max_action_steps must be a positive integer or null"
            )
        if not isinstance(depends_on, list) or any(
            not isinstance(item, str) or not item.strip() for item in depends_on
        ):
            raise ValueError("intent depends_on must be a list of nonempty ids")
        if len(set(depends_on)) != len(depends_on) or intent_id in depends_on:
            raise ValueError(
                "intent dependencies must be distinct and cannot include itself"
            )
        seen.add(intent_id)
        kind = item.get("review_kind")
        if "review_kind" in item and (type(kind) is not str or not kind.strip()):
            raise ValueError("intent review_kind must be nonempty text")
        intents.append(
            Intent(intent_id, objective, priority, tuple(depends_on), max_action_steps, kind)
        )
    for intent in intents:
        unknown = set(intent.depends_on) - seen
        if unknown:
            raise ValueError(
                f"intent {intent.intent_id!r} has unknown dependencies: {sorted(unknown)}"
            )
    try:
        TopologicalSorter({i.intent_id: i.depends_on for i in intents}).prepare()
    except CycleError:
        raise ValueError("cyclic intent dependencies") from None
    return NormalizedMission(tuple(intents), max_workers)


def mission_record(mission: NormalizedMission, *, run_id: str, work: dict, reason: str, action_steps: int) -> dict:
    """Project only allowlisted labels in input order; caller applies output redaction."""
    intents = mission.intents
    labeled = []
    for job in work["jobs"]:
        index = job["job"] - 1
        if index >= len(intents):
            labeled.append({**job, "intent_id": None, "objective": None})
            continue
        intent = intents[index]
        labeled.append({**job, "intent_id": intent.intent_id, "objective": intent.objective})
    return {
        "run_id": run_id, "stop_reason": work["reason"], "operation_reason": reason,
        "max_workers": mission.max_workers, "workers": [], "model_turns": 0,
        "action_steps": action_steps, "action_origins": [], "events": [],
        "mission_events": [], "intent_ledger": labeled, "work_results": "work-results.json",
    }
