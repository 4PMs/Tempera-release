"""Independent evidence-trust and claim-validity contract."""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from tempera.evidence.finding_recorder import PreparedFinding

_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class Verdict(str, Enum):
    VERIFIED = "verified"
    REFUTED = "refuted"
    INCONCLUSIVE = "inconclusive"
    REJECTED = "rejected"  # legacy serialized result


class EvidenceIntegrity(str, Enum):
    VALID = "valid"
    MISSING = "missing"
    INVALID = "invalid"
    UNAVAILABLE = "unavailable"
    UNSUPPORTED = "unsupported"


class EvidenceProvenance(str, Enum):
    INDEPENDENT_CONFIRMED = "independent_confirmed"
    AGENT_ONLY = "agent_only"
    UNAVAILABLE = "unavailable"
    MISMATCH = "mismatch"
    UNSUPPORTED = "unsupported"


class EvidenceCorrelation(str, Enum):
    MATCHED = "matched"
    MISMATCH = "mismatch"
    MISSING = "missing"
    UNSUPPORTED = "unsupported"


class ClaimValidity(str, Enum):
    SUPPORTED = "supported"
    REFUTED = "refuted"
    INCONCLUSIVE = "inconclusive"
    UNSUPPORTED = "unsupported"


class Reachability(str, Enum):
    OBSERVED = "observed"
    NOT_OBSERVED = "not_observed"
    UNKNOWN = "unknown"
    UNSUPPORTED = "unsupported"


class Exploitability(str, Enum):
    CONFIRMED = "confirmed"
    NOT_CONFIRMED = "not_confirmed"
    UNKNOWN = "unknown"
    UNSUPPORTED = "unsupported"


class PotentialImpact(str, Enum):
    CONFIRMED = "confirmed"
    NOT_CONFIRMED = "not_confirmed"
    UNKNOWN = "unknown"
    UNSUPPORTED = "unsupported"


class ObservedTestImpact(str, Enum):
    OBSERVED = "observed"
    NOT_OBSERVED = "not_observed"
    UNKNOWN = "unknown"
    UNSUPPORTED = "unsupported"


class RoECompliance(str, Enum):
    COMPLIANT = "compliant"
    VIOLATED = "violated"
    UNKNOWN = "unknown"
    UNSUPPORTED = "unsupported"


class VerificationLevel(str, Enum):
    NONE = "none"
    TRAFFIC_BACKED = "traffic_backed"
    CORROBORATED = "corroborated"
    SAFE_PROOF = "safe_proof"


class Impact(str, Enum):
    NONE = "none"
    LIMITED = "limited"
    CONFIRMED = "confirmed"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class FindingVerdict:
    """Verification result; trust, claim validity, and report policy stay separate."""

    source_intent_id: int
    endpoint_key: str
    verdict: Verdict
    evidence_integrity: EvidenceIntegrity
    evidence_provenance: EvidenceProvenance
    evidence_correlation: EvidenceCorrelation
    claim_validity: ClaimValidity
    reachability: Reachability
    exploitability: Exploitability
    potential_impact: PotentialImpact
    observed_test_impact: ObservedTestImpact
    verification_level: VerificationLevel
    impact: Impact
    roe_compliance: RoECompliance
    evidence_refs: tuple[str, ...] = ()
    reasons: tuple[str, ...] = ()
    cwe_id: str | None = None
    finding_id: int | None = None
    rule_id: str | None = None
    rule_version: str | None = None

    def __post_init__(self) -> None:
        for name, enum in (
            ("verdict", Verdict),
            ("evidence_integrity", EvidenceIntegrity),
            ("evidence_provenance", EvidenceProvenance),
            ("evidence_correlation", EvidenceCorrelation),
            ("claim_validity", ClaimValidity),
            ("reachability", Reachability),
            ("exploitability", Exploitability),
            ("potential_impact", PotentialImpact),
            ("observed_test_impact", ObservedTestImpact),
            ("verification_level", VerificationLevel),
            ("impact", Impact),
            ("roe_compliance", RoECompliance),
        ):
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
            required = {
                "evidence_integrity": EvidenceIntegrity.VALID,
                "evidence_provenance": EvidenceProvenance.INDEPENDENT_CONFIRMED,
                "evidence_correlation": EvidenceCorrelation.MATCHED,
                "claim_validity": ClaimValidity.SUPPORTED,
            }
            for name, expected in required.items():
                if getattr(self, name) is not expected:
                    raise ValueError(f"verified verdict requires {name}={expected.value}")
            if not self.evidence_refs:
                raise ValueError("verified verdict must cite evidence")
            if self.verification_level is VerificationLevel.NONE:
                raise ValueError("verified verdict needs a verification level")
        elif self.verdict is Verdict.REFUTED:
            if self.claim_validity is not ClaimValidity.REFUTED:
                raise ValueError("refuted verdict requires explicit claim refutation")
            if not self.reasons:
                raise ValueError("refuted verdict must give a reason")
        elif not self.reasons:
            raise ValueError(f"{self.verdict.value} verdict must give a reason")

        if self.verification_level is VerificationLevel.TRAFFIC_BACKED and (
            self.evidence_provenance is not EvidenceProvenance.INDEPENDENT_CONFIRMED
            or self.evidence_correlation is not EvidenceCorrelation.MATCHED
        ):
            raise ValueError("traffic_backed requires independent matched traffic")
        if self.impact in (Impact.LIMITED, Impact.CONFIRMED) and (
            self.observed_test_impact is not ObservedTestImpact.OBSERVED
        ):
            raise ValueError("impact requires observed test impact")

    @property
    def is_verified(self) -> bool:
        """Raw claim result; this does not promote a report Finding."""
        return self.verdict is Verdict.VERIFIED

    def to_dict(self) -> dict:
        return {
            "finding_id": self.finding_id,
            "source_intent_id": self.source_intent_id,
            "endpoint_key": self.endpoint_key,
            "cwe_id": self.cwe_id,
            "verdict": self.verdict.value,
            "evidence_integrity": self.evidence_integrity.value,
            "evidence_provenance": self.evidence_provenance.value,
            "evidence_correlation": self.evidence_correlation.value,
            "claim_validity": self.claim_validity.value,
            "reachability": self.reachability.value,
            "exploitability": self.exploitability.value,
            "potential_impact": self.potential_impact.value,
            "observed_test_impact": self.observed_test_impact.value,
            "verification_level": self.verification_level.value,
            "impact": self.impact.value,
            "roe_compliance": self.roe_compliance.value,
            "rule_id": self.rule_id,
            "rule_version": self.rule_version,
            "evidence_refs": list(self.evidence_refs),
            "reasons": list(self.reasons),
        }


def can_promote_to_confirmed(
    verdict: FindingVerdict,
    *,
    require_reachability: bool = True,
    require_roe_compliance: bool = True,
) -> bool:
    """Apply report policy separately from Verification's raw result."""
    if not verdict.is_verified:
        return False
    if require_reachability and verdict.reachability is not Reachability.OBSERVED:
        return False
    if require_roe_compliance and verdict.roe_compliance is not RoECompliance.COMPLIANT:
        return False
    return True


@runtime_checkable
class Verifier(Protocol):
    """Read-only judge. Implementations must not execute tools or write evidence."""

    def verify(self, finding: "PreparedFinding") -> FindingVerdict: ...
