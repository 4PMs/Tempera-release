"""Small, explicit specialist roster for attack-chain orchestration.

Specialists describe ownership and context boundaries; they do not grant tools.
"""
from __future__ import annotations

from dataclasses import dataclass


ROLES = (
    "orchestrator", "recon", "exploit", "post_exploit", "analyst",
)
PHASE_ROLE = {
    "recon": "recon",
    "exploitation": "exploit",
    "privilege_escalation": "post_exploit",
    "lateral_movement": "post_exploit",
    "pivot": "post_exploit",
    "analysis": "analyst",
}


@dataclass(frozen=True)
class SpecialistAssignment:
    intent_id: str | int
    role: str
    phase: str
    context_scope: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.role not in ROLES or not isinstance(self.phase, str) or not self.phase.strip():
            raise ValueError("invalid specialist assignment")
        if not isinstance(self.context_scope, tuple) or any(not isinstance(item, str) for item in self.context_scope):
            raise ValueError("context_scope must be a tuple of strings")


def assign_specialist(intent: dict) -> SpecialistAssignment:
    phase = str(intent.get("attack_phase") or "analysis").strip().lower()
    role = PHASE_ROLE.get(phase, "orchestrator")
    return SpecialistAssignment(
        intent_id=intent.get("intent_id") or intent.get("id") or "unknown",
        role=role,
        phase=phase,
        context_scope=tuple(str(item) for item in (intent.get("asset_scope") or ())),
    )


def assignments(intents: list[dict] | tuple[dict, ...]) -> list[dict]:
    return [{"intent_id": item.intent_id, "role": item.role, "phase": item.phase,
             "context_scope": list(item.context_scope)}
            for item in (assign_specialist(intent) for intent in intents)]
