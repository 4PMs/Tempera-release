"""Deterministic verification for privacy-preserving Android assessment candidates.

This module does not contact a device and cannot manufacture proof.  It only
correlates already-recorded, independently collected Safe Proof metadata with
the exact inspected APK.  Keeping it separate from the ADB adapter prevents a
candidate detector from marking its own hypothesis as a confirmed finding.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Literal

from .contracts import MobileApplicationProfile, MobileStaticSignal


@dataclass(frozen=True)
class MobileVerificationEvidence:
    """Minimal, non-sensitive record emitted by an independent Gateway.

    ``apk_sha256`` and ``candidate_id`` bind the observation to one inspected
    artifact.  No command output, app data, secrets, or raw device identifier
    belongs in this contract.
    """

    candidate_id: str
    apk_sha256: str
    source: Literal["independent_gateway"]
    safe_proof_approved: bool
    observation: Literal["control_bypass_observed"]
    integrity_verified: bool
    proof_method_id: str
    proof_sha256: str


@dataclass(frozen=True)
class MobileVerificationVerdict:
    candidate_id: str
    status: Literal["verified", "inconclusive", "refuted"]
    vulnerability_verdict: Literal["verified", "inconclusive", "not_verified"]
    reason: str
    missing_evidence: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        data = asdict(self)
        data["missing_evidence"] = list(self.missing_evidence)
        return data


class MobileVerificationEngine:
    """Correlate code-level candidates with independent, approved proof."""

    _SECRET_GUARD_CANDIDATE = "mobile-client-side-secret-guard-review"

    def evaluate(
        self,
        candidate_id: str,
        application: MobileApplicationProfile | None,
        static_signals: tuple[MobileStaticSignal, ...],
        evidence: MobileVerificationEvidence | None = None,
    ) -> MobileVerificationVerdict:
        if candidate_id != self._SECRET_GUARD_CANDIDATE:
            return MobileVerificationVerdict(
                candidate_id=candidate_id,
                status="inconclusive",
                vulnerability_verdict="inconclusive",
                reason="This candidate does not yet define a mobile Safe Proof contract.",
                missing_evidence=("candidate-specific verification contract",),
            )

        categories = {signal.category for signal in static_signals}
        missing: list[str] = []
        if application is None:
            missing.append("inspected application profile")
        if not {"root_tamper_detection", "secret_handling"}.issubset(categories):
            missing.append("correlated root/tamper and secret-handling static signals")
        if evidence is None:
            missing.append("independent Gateway Safe Proof")
        else:
            if application is not None and evidence.apk_sha256 != application.apk_sha256:
                missing.append("Safe Proof bound to the inspected APK hash")
            if evidence.candidate_id != candidate_id:
                missing.append("Safe Proof bound to this candidate")
            if evidence.source != "independent_gateway":
                missing.append("independent Gateway provenance")
            if not evidence.safe_proof_approved:
                missing.append("approved Safe Proof")
            if not evidence.integrity_verified:
                missing.append("integrity-verified evidence")
            if evidence.observation != "control_bypass_observed":
                missing.append("approved control-bypass observation")
            if not evidence.proof_method_id:
                missing.append("approved Safe Proof method")
            if len(evidence.proof_sha256) != 64:
                missing.append("privacy-preserving Safe Proof hash")

        if missing:
            return MobileVerificationVerdict(
                candidate_id=candidate_id,
                status="inconclusive",
                vulnerability_verdict="inconclusive",
                reason="The candidate has not met the independent evidence threshold for confirmation.",
                missing_evidence=tuple(missing),
            )
        return MobileVerificationVerdict(
            candidate_id=candidate_id,
            status="verified",
            vulnerability_verdict="verified",
            reason="An approved independent Gateway Safe Proof corroborated the code-level candidate for the inspected APK.",
        )
