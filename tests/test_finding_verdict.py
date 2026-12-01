import unittest

from tempera.evidence.finding_recorder import PreparedFinding
from tempera.verification import (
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

DIGEST_A = "a" * 64
DIGEST_B = "b" * 64


def prepared(**overrides) -> PreparedFinding:
    base = dict(
        source_intent_id=1,
        fact_ids=(10,),
        name="Exposed metrics endpoint",
        severity="medium",
        summary="/metrics is readable without auth",
        evidence=((DIGEST_A, "proof"),),
        endpoint_key="endpoint:http://target/metrics",
        cwe_id="CWE-200",
    )
    base.update(overrides)
    return PreparedFinding(**base)


def verdict(**overrides) -> FindingVerdict:
    base = dict(
        source_intent_id=1,
        endpoint_key="endpoint:http://target/metrics",
        verdict="verified",
        evidence_integrity="valid",
        evidence_provenance="independent_confirmed",
        evidence_correlation="matched",
        claim_validity="supported",
        reachability="observed",
        exploitability="unknown",
        potential_impact="unknown",
        observed_test_impact="unknown",
        verification_level="traffic_backed",
        impact="none",
        roe_compliance="compliant",
        evidence_refs=(DIGEST_A,),
    )
    base.update(overrides)
    return FindingVerdict(**base)


class FindingVerdictContract(unittest.TestCase):
    def test_verified_requires_evidence(self):
        with self.assertRaises(ValueError):
            verdict(evidence_refs=())

    def test_verified_requires_a_verification_level(self):
        with self.assertRaises(ValueError):
            verdict(verification_level="none")

    def test_rejected_and_inconclusive_require_reasons(self):
        for value in ("rejected", "inconclusive"):
            with self.subTest(value):
                with self.assertRaises(ValueError):
                    verdict(verdict=value, verification_level="none",
                            impact="none", evidence_refs=(),
                            evidence_integrity="missing", evidence_provenance="unavailable",
                            evidence_correlation="missing", claim_validity="inconclusive",
                            reachability="unknown", exploitability="unknown",
                            potential_impact="unknown", observed_test_impact="unknown",
                            roe_compliance="unknown")
                ok = verdict(verdict=value, verification_level="none",
                             impact="none", evidence_refs=(), reasons=("why",),
                             evidence_integrity="missing", evidence_provenance="unavailable",
                             evidence_correlation="missing", claim_validity="inconclusive",
                             reachability="unknown", exploitability="unknown",
                             potential_impact="unknown", observed_test_impact="unknown",
                             roe_compliance="unknown")
                self.assertFalse(ok.is_verified)

    def test_only_verified_can_confirm_impact(self):
        with self.assertRaises(ValueError):
            verdict(verdict="inconclusive", impact="confirmed",
                    observed_test_impact="unknown", reasons=("unclear",))

    def test_refuted_requires_explicit_claim_refutation(self):
        with self.assertRaises(ValueError):
            verdict(verdict="refuted", claim_validity="inconclusive",
                    reasons=("unclear",))
        item = verdict(verdict="refuted", claim_validity="refuted",
                       evidence_provenance="agent_only",
                       evidence_correlation="matched",
                       verification_level="none",
                       reasons=("observed response contradicts the claim",))
        self.assertFalse(item.is_verified)

    def test_evidence_refs_must_be_unique_sha256(self):
        with self.assertRaises(ValueError):
            verdict(evidence_refs=("not-a-digest",))
        with self.assertRaises(ValueError):
            verdict(evidence_refs=(DIGEST_A, DIGEST_A))

    def test_requires_endpoint_key(self):
        with self.assertRaises(ValueError):
            verdict(endpoint_key="")

    def test_requires_valid_identity_fields(self):
        with self.assertRaises(ValueError):
            verdict(source_intent_id=0)
        with self.assertRaises(ValueError):
            verdict(reasons=("",), verdict="rejected", impact="none")
        with self.assertRaises(ValueError):
            verdict(finding_id=0)

    def test_strings_are_coerced_and_unknown_values_rejected(self):
        item = verdict()
        self.assertIs(item.verdict, Verdict.VERIFIED)
        self.assertIs(item.evidence_integrity, EvidenceIntegrity.VALID)
        self.assertIs(item.evidence_provenance, EvidenceProvenance.INDEPENDENT_CONFIRMED)
        self.assertIs(item.evidence_correlation, EvidenceCorrelation.MATCHED)
        self.assertIs(item.claim_validity, ClaimValidity.SUPPORTED)
        self.assertIs(item.reachability, Reachability.OBSERVED)
        self.assertIs(item.exploitability, Exploitability.UNKNOWN)
        self.assertIs(item.potential_impact, PotentialImpact.UNKNOWN)
        self.assertIs(item.observed_test_impact, ObservedTestImpact.UNKNOWN)
        self.assertIs(item.verification_level, VerificationLevel.TRAFFIC_BACKED)
        self.assertIs(item.impact, Impact.NONE)
        self.assertIs(item.roe_compliance, RoECompliance.COMPLIANT)
        with self.assertRaises(ValueError):
            verdict(verdict="maybe")

    def test_report_promotion_is_separate_from_verification(self):
        self.assertTrue(verdict().is_verified)
        self.assertTrue(can_promote_to_confirmed(verdict()))
        self.assertFalse(can_promote_to_confirmed(
            verdict(reachability="unknown"), require_reachability=True,
        ))

    def test_verdict_is_immutable(self):
        with self.assertRaises(Exception):
            verdict().verdict = Verdict.REJECTED

    def test_to_dict_is_json_ready_and_keeps_evidence_ids(self):
        data = verdict(finding_id=7, evidence_refs=(DIGEST_A, DIGEST_B)).to_dict()
        self.assertEqual(data["verdict"], "verified")
        self.assertEqual(data["evidence_refs"], [DIGEST_A, DIGEST_B])
        self.assertEqual(data["finding_id"], 7)


class FakeVerifier:
    """Stand-in for the orchestration side to integrate against."""

    def verify(self, finding: PreparedFinding) -> FindingVerdict:
        return FindingVerdict(
            source_intent_id=finding.source_intent_id,
            endpoint_key=finding.endpoint_key,
            cwe_id=finding.cwe_id,
            verdict="verified",
            evidence_integrity="valid",
            evidence_provenance="independent_confirmed",
            evidence_correlation="matched",
            claim_validity="supported",
            reachability="observed",
            exploitability="unknown",
            potential_impact="unknown",
            observed_test_impact="unknown",
            verification_level="traffic_backed",
            impact="none",
            roe_compliance="compliant",
            evidence_refs=tuple(digest for digest, _ in finding.evidence),
        )


class VerifierProtocol(unittest.TestCase):
    def test_fake_satisfies_protocol_and_keeps_evidence_ids(self):
        verifier = FakeVerifier()
        self.assertIsInstance(verifier, Verifier)
        result = verifier.verify(prepared())
        self.assertEqual(result.evidence_refs, (DIGEST_A,))
        self.assertEqual(result.source_intent_id, 1)


class DeterministicVerifierCases(unittest.TestCase):
    """Skeleton for the rule-based verifier (next step). Unskip as it lands."""

    @unittest.skip("rule-based verifier not implemented yet")
    def test_clear_evidence_is_verified(self):
        ...

    @unittest.skip("rule-based verifier not implemented yet")
    def test_missing_or_unreadable_evidence_is_inconclusive(self):
        ...

    @unittest.skip("rule-based verifier not implemented yet")
    def test_normal_behavior_is_rejected_as_false_positive(self):
        ...

    @unittest.skip("rule-based verifier not implemented yet")
    def test_verifier_never_writes_to_evidence_store(self):
        ...

    @unittest.skip("rule-based verifier not implemented yet")
    def test_evidence_ids_survive_into_report(self):
        ...


if __name__ == "__main__":
    unittest.main()
