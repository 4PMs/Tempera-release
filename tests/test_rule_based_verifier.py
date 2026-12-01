import unittest

from tempera.evidence.finding_recorder import PreparedFinding
from tempera.verification import (
    ClaimSpec,
    ClaimValidity,
    EvidenceCorrelation,
    EvidenceIntegrity,
    EvidenceProvenance,
    Impact,
    RuleBasedVerifier,
    Verdict,
)
from tempera.verification.reader import EvidenceCapture


DIGEST = "a" * 64


def prepared(**overrides):
    values = dict(
        source_intent_id=3,
        fact_ids=(9,),
        name="Candidate",
        severity="medium",
        summary="candidate summary",
        evidence=((DIGEST, "proof"),),
        endpoint_key="endpoint:http://target.test/admin",
        task_id=7,
    )
    values.update(overrides)
    return PreparedFinding(**values)


class Reader:
    def __init__(self, *, captures=True, read_error=None, task_id=7,
                 endpoint_key=None, provenance=EvidenceProvenance.AGENT_ONLY):
        self.captures = captures
        self.read_error = read_error
        self.task_id = task_id
        self.endpoint_key = endpoint_key
        self.provenance = provenance

    def read(self, digest):
        if self.read_error:
            raise ValueError(self.read_error)
        return b"evidence"

    def read_captures(self, *, task_id, intent_id, digest):
        if not self.captures or task_id != self.task_id:
            return ()
        return (EvidenceCapture(
            capture_id=11,
            task_id=task_id,
            intent_id=intent_id,
            request_digest="b" * 64,
            status_code=200,
            response_sha256=digest,
            captured_at="2026-12-01T00:00:00Z",
            provenance=self.provenance,
            endpoint_key=self.endpoint_key,
        ),)


class RuleBasedVerifierTests(unittest.TestCase):
    def test_normal_proof_does_not_become_verified(self):
        result = RuleBasedVerifier(Reader()).verify(prepared())
        self.assertIs(result.verdict, Verdict.INCONCLUSIVE)
        self.assertIs(result.evidence_integrity, EvidenceIntegrity.VALID)
        self.assertIs(result.evidence_provenance, EvidenceProvenance.AGENT_ONLY)
        self.assertIs(result.evidence_correlation, EvidenceCorrelation.UNSUPPORTED)
        self.assertIs(result.impact, Impact.UNKNOWN)

    def test_missing_claim_rule_is_inconclusive(self):
        result = RuleBasedVerifier(Reader()).verify(
            prepared(claim_spec=ClaimSpec("http_exposure", (DIGEST,)))
        )
        self.assertIs(result.verdict, Verdict.INCONCLUSIVE)
        self.assertIn("VerificationRule", " ".join(result.reasons))

    def test_other_run_or_endpoint_has_no_promotable_correlation(self):
        result = RuleBasedVerifier(Reader(captures=False)).verify(prepared(task_id=99))
        self.assertIs(result.verdict, Verdict.INCONCLUSIVE)
        self.assertIs(result.evidence_provenance, EvidenceProvenance.UNAVAILABLE)

        mismatch = RuleBasedVerifier(Reader(endpoint_key="endpoint:http://other.test/"))\
            .verify(prepared())
        self.assertIs(mismatch.evidence_correlation, EvidenceCorrelation.MISMATCH)

    def test_hash_or_read_error_is_not_claim_refutation(self):
        result = RuleBasedVerifier(Reader(read_error="evidence integrity check failed")).verify(
            prepared()
        )
        self.assertIs(result.verdict, Verdict.INCONCLUSIVE)
        self.assertIs(result.evidence_integrity, EvidenceIntegrity.INVALID)

    def test_verifier_is_read_only_and_does_not_call_tools(self):
        reader = Reader()
        RuleBasedVerifier(reader).verify(prepared())
        self.assertFalse(hasattr(reader, "write"))

    def test_supported_claim_needs_independent_gateway_correlation(self):
        reader = Reader(
            endpoint_key="endpoint:http://target.test/admin",
            provenance=EvidenceProvenance.INDEPENDENT_CONFIRMED,
        )
        result = RuleBasedVerifier(reader).verify(prepared(
            claim_spec=ClaimSpec(
                "http_status", (DIGEST,), (("status_code", "200"),),
            ),
        ))
        self.assertIs(result.verdict, Verdict.VERIFIED)
        self.assertIs(result.claim_validity, ClaimValidity.SUPPORTED)

    def test_explicitly_wrong_status_is_refuted(self):
        result = RuleBasedVerifier(Reader()).verify(prepared(
            claim_spec=ClaimSpec("http_status", (DIGEST,), (("status_code", "500"),)),
        ))
        self.assertIs(result.verdict, Verdict.REFUTED)
        self.assertIs(result.claim_validity, ClaimValidity.REFUTED)


if __name__ == "__main__":
    unittest.main()
