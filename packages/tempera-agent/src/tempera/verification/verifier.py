"""Deterministic first-stage verification without network or LLM calls."""
from __future__ import annotations

from collections.abc import Mapping

from tempera.evidence.finding_recorder import PreparedFinding
from tempera.verification.claims import CLAIM_PARAMETER, VerificationRule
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
)
from tempera.verification.reader import EvidenceReader
from tempera.verification.signatures import SIGNATURES


DEFAULT_VERIFICATION_RULES = {
    "http_status": VerificationRule(
        rule_id="http.status_equals.v1",
        version="1",
        claim_type="http_status",
        apply_conditions=("captured HTTP response",),
        required_evidence=("proof",),
        decision_criteria=("status_code equals claimed status_code",),
        limitations=("does not establish exploitability or impact",),
    ),
    "http_body_contains": VerificationRule(
        rule_id="http.body_contains.v1",
        version="1",
        claim_type="http_body_contains",
        apply_conditions=("readable filtered response body",),
        required_evidence=("proof",),
        decision_criteria=("filtered body contains claimed marker",),
        limitations=("does not establish exploitability or impact",),
    ),
    "exposure_signature": VerificationRule(
        rule_id="http.exposure_signature.v1",
        version="1",
        claim_type="exposure_signature",
        apply_conditions=("captured successful HTTP response", "readable stored response body"),
        required_evidence=("proof",),
        decision_criteria=("status is 2xx", "stored body has the named system-owned exposure signature"),
        limitations=("shape of the exposure only; does not establish exploitability or impact",),
    ),
}


class RuleBasedVerifier:
    """Evaluate trust gates and the small set of trusted HTTP claim rules."""

    def __init__(self, evidence: EvidenceReader,
                 rules: Mapping[str, VerificationRule] | None = None):
        self.evidence = evidence
        self.rules = dict(DEFAULT_VERIFICATION_RULES if rules is None else rules)

    @staticmethod
    def _parameters(finding: PreparedFinding) -> dict[str, str]:
        return dict(finding.claim_spec.parameters) if finding.claim_spec else {}

    def _evaluate_claim(self, finding: PreparedFinding, rule: VerificationRule,
                        captures) -> tuple[ClaimValidity, tuple[str, ...]]:
        claim = finding.claim_spec
        if claim is None:
            return ClaimValidity.UNSUPPORTED, ("finding has no ClaimSpec",)
        refs = set(digest for digest, _role in finding.evidence)
        if claim.evidence_refs and not set(claim.evidence_refs).issubset(refs):
            return ClaimValidity.INCONCLUSIVE, ("ClaimSpec references evidence outside the Finding",)
        params = self._parameters(finding)
        if rule.claim_type == "http_status":
            expected = params.get(CLAIM_PARAMETER["http_status"])
            if expected is None:
                return ClaimValidity.INCONCLUSIVE, ("http_status claim requires status_code",)
            try:
                expected_code = int(expected)
            except ValueError:
                return ClaimValidity.INCONCLUSIVE, ("http_status status_code is not an integer",)
            observed = {capture.status_code for capture in captures}
            if not observed:
                return ClaimValidity.INCONCLUSIVE, ("no observed HTTP status is available",)
            if expected_code in observed:
                return ClaimValidity.SUPPORTED, ()
            return ClaimValidity.REFUTED, (f"observed status codes do not include {expected_code}",)
        if rule.claim_type == "http_body_contains":
            marker = params.get(CLAIM_PARAMETER["http_body_contains"])
            if not marker:
                return ClaimValidity.INCONCLUSIVE, ("http_body_contains claim requires marker",)
            for digest, _role in finding.evidence:
                try:
                    body = self.evidence.read(digest)
                except ValueError:
                    continue
                if marker.encode("utf-8") in body:
                    return ClaimValidity.SUPPORTED, ()
            return ClaimValidity.REFUTED, ("observed filtered body does not contain the claimed marker",)
        if rule.claim_type == "exposure_signature":
            matcher = SIGNATURES.get(params.get(CLAIM_PARAMETER["exposure_signature"], ""))
            if matcher is None:
                return ClaimValidity.INCONCLUSIVE, ("exposure_signature claim names no known signature",)
            if not any(200 <= capture.status_code < 300 for capture in captures):
                return ClaimValidity.REFUTED, ("the observed response was not a success status",)
            readable = redacted = False
            for digest, _role in finding.evidence:
                try:
                    body = self.evidence.read(digest)
                except ValueError:
                    continue
                readable = True
                redacted = redacted or b"[REDACTED" in body
                if matcher(body.decode("utf-8", errors="replace")):
                    return ClaimValidity.SUPPORTED, ()
            if not readable:
                return ClaimValidity.INCONCLUSIVE, ("no readable stored response body",)
            if redacted:
                # Parts were removed to protect sensitive values, so a missing shape may be what was removed: not a refutation.
                return ClaimValidity.INCONCLUSIVE, ("the stored response was redacted for protection; its shape cannot be fully checked",)
            return ClaimValidity.REFUTED, ("the stored response does not have the claimed exposure signature",)
        return ClaimValidity.UNSUPPORTED, ("VerificationRule evaluator is not implemented",)

    def verify(self, finding: PreparedFinding) -> FindingVerdict:
        refs = tuple(digest for digest, _role in finding.evidence)
        reasons: list[str] = []
        integrity = EvidenceIntegrity.VALID if refs else EvidenceIntegrity.MISSING

        if not refs:
            reasons.append("finding has no evidence references")

        for digest in refs:
            try:
                self.evidence.read(digest)
            except ValueError as exc:
                integrity = EvidenceIntegrity.INVALID if "integrity" in str(exc).lower() else EvidenceIntegrity.UNAVAILABLE
                reasons.append(f"evidence {digest} could not be read: {exc}")

        captures = ()
        if finding.task_id is not None:
            captures = tuple(
                capture
                for digest in refs
                for capture in self.evidence.read_captures(
                    task_id=finding.task_id,
                    intent_id=finding.source_intent_id,
                    digest=digest,
                )
            )
        else:
            reasons.append("task_id is unavailable for evidence correlation")

        provenances = {capture.provenance for capture in captures}
        if not captures:
            provenance = EvidenceProvenance.UNAVAILABLE
        elif provenances == {EvidenceProvenance.INDEPENDENT_CONFIRMED}:
            provenance = EvidenceProvenance.INDEPENDENT_CONFIRMED
        elif provenances == {EvidenceProvenance.AGENT_ONLY}:
            provenance = EvidenceProvenance.AGENT_ONLY
        else:
            provenance = EvidenceProvenance.MISMATCH
        if provenance is EvidenceProvenance.MISMATCH:
            reasons.append("contradicted: the Gateway's observation does not agree with the Agent's capture")

        endpoint_keys = {capture.endpoint_key for capture in captures}
        if not captures or None in endpoint_keys:
            correlation = EvidenceCorrelation.UNSUPPORTED
            reasons.append("independent Gateway provenance and endpoint correlation are unavailable")
        elif all(finding.endpoint_key in {capture.endpoint_key, *getattr(capture, "alt_endpoint_keys", ())}
                 for capture in captures):
            correlation = EvidenceCorrelation.MATCHED
        else:
            correlation = EvidenceCorrelation.MISMATCH
            reasons.append("contradicted: evidence endpoint does not match the Finding endpoint")

        rule = None
        if finding.claim_spec is None:
            reasons.append("finding has no ClaimSpec")
        else:
            rule = self.rules.get(finding.claim_spec.claim_type)
            if rule is None:
                reasons.append("no trusted VerificationRule applies to ClaimSpec")
            elif rule.claim_type != finding.claim_spec.claim_type:
                reasons.append("VerificationRule claim type mismatch")

        claim_validity = ClaimValidity.UNSUPPORTED
        if rule is not None and integrity is EvidenceIntegrity.VALID and captures:
            claim_validity, claim_reasons = self._evaluate_claim(finding, rule, captures)
            reasons.extend(claim_reasons)
        elif rule is not None:
            claim_validity = ClaimValidity.INCONCLUSIVE

        if claim_validity is ClaimValidity.REFUTED:
            verdict = Verdict.REFUTED
        elif (
            claim_validity is ClaimValidity.SUPPORTED
            and integrity is EvidenceIntegrity.VALID
            and provenance is EvidenceProvenance.INDEPENDENT_CONFIRMED
            and correlation is EvidenceCorrelation.MATCHED
        ):
            verdict = Verdict.VERIFIED
        else:
            verdict = Verdict.INCONCLUSIVE
            if claim_validity is ClaimValidity.SUPPORTED:
                reasons.append("claim is supported but trusted independent correlation is incomplete")
        verification_level = (
            VerificationLevel.TRAFFIC_BACKED
            if provenance is EvidenceProvenance.INDEPENDENT_CONFIRMED
            and correlation is EvidenceCorrelation.MATCHED
            else VerificationLevel.NONE
        )

        return FindingVerdict(
            source_intent_id=finding.source_intent_id,
            endpoint_key=finding.endpoint_key,
            cwe_id=finding.cwe_id,
            verdict=verdict,
            evidence_integrity=integrity,
            evidence_provenance=provenance,
            evidence_correlation=correlation,
            claim_validity=claim_validity,
            reachability=(Reachability.OBSERVED if captures else Reachability.UNKNOWN),
            exploitability=Exploitability.UNKNOWN,
            potential_impact=PotentialImpact.UNKNOWN,
            observed_test_impact=ObservedTestImpact.UNKNOWN,
            verification_level=verification_level,
            impact=Impact.UNKNOWN,
            roe_compliance=RoECompliance.UNKNOWN,
            evidence_refs=refs,
            reasons=tuple(dict.fromkeys(reasons)),
            rule_id=rule.rule_id if rule else None,
            rule_version=rule.version if rule else None,
        )
