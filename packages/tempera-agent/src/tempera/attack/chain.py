"""Phase and authorization contracts for post-recon attack chains.

This module records escalation/lateral/pivot intent; it never bypasses RoE or
executes a technique by itself.
"""
from __future__ import annotations

from dataclasses import dataclass


PHASES = ("recon", "exploitation", "privilege_escalation", "lateral_movement", "pivot", "analysis")
HIGH_IMPACT_PHASES = frozenset({"privilege_escalation", "lateral_movement", "pivot"})


@dataclass(frozen=True)
class AttackStep:
    step_id: str
    phase: str
    target: str
    requires_approval: bool = False
    container_id: str | None = None
    depends_on: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.phase not in PHASES or not self.step_id.strip() or not self.target.strip():
            raise ValueError("invalid attack step")
        if self.phase in HIGH_IMPACT_PHASES and not self.requires_approval:
            raise ValueError("high-impact attack steps require explicit approval")


def validate_chain(steps: list[AttackStep] | tuple[AttackStep, ...]) -> None:
    ids = {step.step_id for step in steps}
    if len(ids) != len(steps):
        raise ValueError("attack step ids must be unique")
    for step in steps:
        if any(dependency not in ids for dependency in step.depends_on):
            raise ValueError("attack step dependency is unknown")
