"""Judgement: decide verified / rejected / inconclusive for a finding candidate.

verification/ judges; tempera.validator proposes candidates. Read-only on
evidence, no tool execution. See docs/architecture/MODULE_MAP.md.
"""
from tempera.verification.contracts import (
    ClaimValidity,
    EvidenceCorrelation,
    EvidenceIntegrity,
    EvidenceProvenance,
    Exploitability,
    FindingVerdict,
    Impact,
    ObservedTestImpact,
    PotentialImpact,
    Reachability,
    RoECompliance,
    Verdict,
    VerificationLevel,
    Verifier,
    can_promote_to_confirmed,
)
from tempera.verification.claims import ClaimSpec, VerificationRule
from tempera.verification.reader import (
    EvidenceCapture, EvidenceReader, GatewayEvidenceReader, TaskEvidenceReader,
)
from tempera.verification.state import (
    FindingState,
    state_for_verdict,
    validate_finding_transition,
)
from tempera.verification.safe_proof import SafeProofEngine, SafeProofResult

__all__ = [
    "ClaimSpec", "ClaimValidity", "EvidenceCorrelation", "EvidenceIntegrity",
    "EvidenceCapture", "EvidenceProvenance", "EvidenceReader", "GatewayEvidenceReader", "Exploitability",
    "FindingState", "FindingVerdict",
    "Impact", "ObservedTestImpact", "PotentialImpact", "Reachability",
    "RoECompliance", "RuleBasedVerifier", "TaskEvidenceReader", "Verdict",
    "VerificationLevel", "VerificationRule", "Verifier",
    "SafeProofEngine", "SafeProofResult",
    "can_promote_to_confirmed", "state_for_verdict",
    "validate_finding_transition",
]


def __getattr__(name):
    if name == "RuleBasedVerifier":
        from tempera.verification.verifier import RuleBasedVerifier
        return RuleBasedVerifier
    raise AttributeError(name)
