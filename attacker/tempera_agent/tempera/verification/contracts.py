"""Data contract between FindingRecorder and the report.

Flow: FindingRequest -> FindingRecorder.prepare() -> PreparedFinding
      -> Verifier.verify() -> FindingVerdict -> Report

Rules the contract enforces:
- A Verifier only reads evidence; it never creates or edits it.
- ``verified`` must cite at least one sha256 evidence digest and a real
  verification level. Only ``verified`` is reported as a confirmed finding.
- ``rejected`` and ``inconclusive`` must say why.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Protocol, runtime_checkable

from tempera.evidence.finding_recorder import PreparedFinding

_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class Verdict(str, Enum):
    VERIFIED = "verified"
    REJECTED = "rejected"
    INCONCLUSIVE = "inconclusive"


class VerificationLevel(str, Enum):
    NONE = "none"                      # nothing independent was checked
    TRAFFIC_BACKED = "traffic_backed"  # committed HTTP traffic supports the claim
    CORROBORATED = "corroborated"      # a second independent evidence source agrees
    SAFE_PROOF = "safe_proof"          # proven through an approved non-destructive method


class Impact(str, Enum):
    NONE = "none"
    LIMITED = "limited"
    CONFIRMED = "confirmed"


@dataclass(frozen=True)
class FindingVerdict:
    """Outcome of verifying one PreparedFinding."""

    source_intent_id: int
    endpoint_key: str
    verdict: Verdict
    verification_level: VerificationLevel
    impact: Impact
    evidence_refs: tuple[str, ...] = ()
    reasons: tuple[str, ...] = ()
    cwe_id: str | None = None
    finding_id: int | None = None  # set once the finding is committed to TaskStore

    def __post_init__(self) -> None:
        # Coerce plain strings so callers can pass "verified" etc.
        for name, enum in (("verdict", Verdict),
                           ("verification_level", VerificationLevel),
                           ("impact", Impact)):
            object.__setattr__(self, name, enum(getattr(self, name)))
        object.__setattr__(self, "evidence_refs", tuple(self.evidence_refs))
        object.__setattr__(self, "reasons", tuple(self.reasons))

        if type(self.source_intent_id) is not int or self.source_intent_id <= 0:
            raise ValueError("verdict requires a positive source_intent_id")
        if not isinstance(self.endpoint_key, str) or not self.endpoint_key.strip():
            raise ValueError("verdict requires an endpoint_key")
        for digest in self.evidence_refs:
            if not isinstance(digest, str) or not _SHA256.fullmatch(digest):
                raise ValueError(f"evidence ref is not a sha256 digest: {digest!r}")
        if len(set(self.evidence_refs)) != len(self.evidence_refs):
            raise ValueError("evidence refs must be unique")
        if any(not isinstance(reason, str) or not reason.strip() for reason in self.reasons):
            raise ValueError("verdict reasons must be non-empty strings")
        if self.finding_id is not None and (
                type(self.finding_id) is not int or self.finding_id <= 0
        ):
            raise ValueError("finding_id must be a positive integer")

        if self.verdict is Verdict.VERIFIED:
            if not self.evidence_refs:
                raise ValueError("verified verdict must cite evidence")
            if self.verification_level is VerificationLevel.NONE:
                raise ValueError("verified verdict needs a verification level")
        else:
            if not self.reasons:
                raise ValueError(f"{self.verdict.value} verdict must give a reason")
            if self.impact is Impact.CONFIRMED:
                raise ValueError("only a verified verdict can confirm impact")

    @property
    def is_confirmed(self) -> bool:
        """True only for findings the report may list as confirmed."""
        return self.verdict is Verdict.VERIFIED

    def to_dict(self) -> dict:
        return {
            "finding_id": self.finding_id,
            "source_intent_id": self.source_intent_id,
            "endpoint_key": self.endpoint_key,
            "cwe_id": self.cwe_id,
            "verdict": self.verdict.value,
            "verification_level": self.verification_level.value,
            "impact": self.impact.value,
            "evidence_refs": list(self.evidence_refs),
            "reasons": list(self.reasons),
        }


@runtime_checkable
class Verifier(Protocol):
    """Read-only judge. Implementations must not execute tools or write evidence."""

    def verify(self, finding: PreparedFinding) -> FindingVerdict: ...
