"""Agent claims and system-owned verification rule metadata."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ClaimSpec:
    """Structured claim data; it never selects or changes the verification rule."""

    claim_type: str
    evidence_refs: tuple[str, ...] = ()
    parameters: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.claim_type, str) or not self.claim_type.strip():
            raise ValueError("claim_type must be a non-empty string")
        if len(set(self.evidence_refs)) != len(self.evidence_refs):
            raise ValueError("claim evidence refs must be unique")
        if any(
            not isinstance(key, str) or not key.strip()
            or not isinstance(value, str)
            for key, value in self.parameters
        ):
            raise ValueError("claim parameters must be string key/value pairs")


@dataclass(frozen=True)
class VerificationRule:
    """System-owned rule description, independent of the agent's ClaimSpec."""

    rule_id: str
    version: str
    claim_type: str
    apply_conditions: tuple[str, ...]
    required_evidence: tuple[str, ...]
    decision_criteria: tuple[str, ...]
    limitations: tuple[str, ...]

    def __post_init__(self) -> None:
        for name in ("rule_id", "version", "claim_type"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-empty string")
        if not self.decision_criteria:
            raise ValueError("verification rule needs decision criteria")
