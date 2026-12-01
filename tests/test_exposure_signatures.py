"""System-owned exposure signatures: valid claims, wrong claims and thin evidence, and what never becomes VERIFIED."""
import unittest

from tempera.evidence.finding_recorder import PreparedFinding
from tempera.verification import ClaimSpec, ClaimValidity, EvidenceProvenance, RuleBasedVerifier, Verdict
from tempera.verification.reader import EvidenceCapture
from tempera.verification.signatures import SIGNATURES, dotenv_file, prometheus_metrics

DIGEST = "a" * 64
ENDPOINT = "endpoint:http://target.test/metrics"

METRICS = b"# HELP http_requests_total Total requests\n# TYPE http_requests_total counter\nhttp_requests_total{route=\"/x\"} 18211\n"
HEALTH = b'{"status":"ok"}'
ROBOTS = b"User-agent: *\nDisallow: /admin\n"
DOTENV_MASKED = b"APP_ENV=production\nDB_HOST=10.0.0.12\nDB_PASSWORD=[REDACTED:secret]\nSECRET_KEY=[REDACTED:secret]\n"
HTML = b"<html><body>Demo Shop</body></html>"


class Reader:
    def __init__(self, body, *, status=200, provenance=EvidenceProvenance.AGENT_ONLY, endpoint_key=None):
        self.body, self.status, self.provenance, self.endpoint_key = body, status, provenance, endpoint_key

    def read(self, digest):
        if self.body is None:
            raise ValueError("unknown evidence object")
        return self.body

    def read_captures(self, *, task_id, intent_id, digest):
        return (EvidenceCapture(capture_id=1, task_id=task_id, intent_id=intent_id, request_digest="b" * 64,
                                status_code=self.status, response_sha256=digest, captured_at="2026-12-01T00:00:00Z",
                                provenance=self.provenance, endpoint_key=self.endpoint_key),)


def finding(signature="prometheus_metrics", claim_type="exposure_signature", parameters=None):
    parameters = {"signature": signature} if parameters is None else parameters
    return PreparedFinding(source_intent_id=3, fact_ids=(9,), name="Exposure", severity="medium", summary="s",
                           evidence=((DIGEST, "proof"),), endpoint_key=ENDPOINT, task_id=7,
                           claim_spec=ClaimSpec(claim_type=claim_type, parameters=tuple(sorted(parameters.items()))))


def verify(body, **kwargs):
    reader_args = {k: kwargs.pop(k) for k in ("status", "provenance", "endpoint_key") if k in kwargs}
    return RuleBasedVerifier(Reader(body, **reader_args)).verify(finding(**kwargs))


class Signatures(unittest.TestCase):
    def test_the_shape_of_each_exposure_is_recognised(self):
        self.assertTrue(prometheus_metrics(METRICS.decode()))
        self.assertTrue(dotenv_file(DOTENV_MASKED.decode()))  # still holds when the values were masked

    def test_normal_content_does_not_match(self):
        for body in (HEALTH, ROBOTS, HTML):
            with self.subTest(body[:12]):
                self.assertFalse(prometheus_metrics(body.decode()))
                self.assertFalse(dotenv_file(body.decode()))

    def test_a_dotenv_without_secret_named_keys_is_not_an_exposure(self):
        self.assertFalse(dotenv_file("APP_ENV=production\nLOG_LEVEL=info\n"))

    def test_the_list_is_closed(self):
        self.assertEqual(sorted(SIGNATURES), ["dotenv_file", "prometheus_metrics"])


class Claims(unittest.TestCase):
    def test_a_valid_claim_is_supported_but_agent_only_evidence_is_never_verified(self):
        result = verify(METRICS)
        self.assertIs(result.claim_validity, ClaimValidity.SUPPORTED)
        self.assertIs(result.verdict, Verdict.INCONCLUSIVE)
        self.assertIs(result.evidence_provenance, EvidenceProvenance.AGENT_ONLY)

    def test_with_independent_matching_evidence_a_supported_claim_is_verified(self):
        result = verify(METRICS, provenance=EvidenceProvenance.INDEPENDENT_CONFIRMED, endpoint_key=ENDPOINT)
        self.assertIs(result.verdict, Verdict.VERIFIED)
        self.assertEqual(result.rule_id, "http.exposure_signature.v1")

    def test_a_wrong_claim_is_refuted_even_with_independent_evidence(self):
        for body in (HEALTH, ROBOTS, HTML):
            with self.subTest(body[:12]):
                result = verify(body, provenance=EvidenceProvenance.INDEPENDENT_CONFIRMED, endpoint_key=ENDPOINT)
                self.assertIs(result.claim_validity, ClaimValidity.REFUTED)
                self.assertIs(result.verdict, Verdict.REFUTED)

    def test_the_claimed_signature_must_be_the_one_the_body_has(self):
        result = verify(METRICS, signature="dotenv_file", provenance=EvidenceProvenance.INDEPENDENT_CONFIRMED,
                        endpoint_key=ENDPOINT)
        self.assertIs(result.verdict, Verdict.REFUTED)

    def test_a_masked_dotenv_claim_is_supported(self):
        result = verify(DOTENV_MASKED, signature="dotenv_file", provenance=EvidenceProvenance.INDEPENDENT_CONFIRMED,
                        endpoint_key="endpoint:http://target.test/metrics")
        self.assertIs(result.verdict, Verdict.VERIFIED)

    def test_a_body_whose_shape_was_removed_for_protection_is_inconclusive_not_refuted(self):
        # The screener replaced the secret-named lines wholesale: what is left no longer shows the shape, but that is not proof
        # that the exposure was absent.
        stripped = bytes([10]).join([b"APP_ENV=production", b"DB_HOST=10.0.0.12", b"[REDACTED]", b"[REDACTED]", b""])
        result = verify(stripped, signature="dotenv_file", provenance=EvidenceProvenance.INDEPENDENT_CONFIRMED,
                        endpoint_key=ENDPOINT)
        self.assertIs(result.claim_validity, ClaimValidity.INCONCLUSIVE)
        self.assertIs(result.verdict, Verdict.INCONCLUSIVE)
        self.assertTrue(any("redacted for protection" in reason for reason in result.reasons))

    def test_a_different_body_without_any_redaction_is_still_refuted(self):
        result = verify(HEALTH, signature="dotenv_file", provenance=EvidenceProvenance.INDEPENDENT_CONFIRMED,
                        endpoint_key=ENDPOINT)
        self.assertIs(result.verdict, Verdict.REFUTED)

    def test_a_failed_status_cannot_support_an_exposure(self):
        for status in (401, 403, 404, 500):
            with self.subTest(status):
                result = verify(METRICS, status=status, provenance=EvidenceProvenance.INDEPENDENT_CONFIRMED,
                                endpoint_key=ENDPOINT)
                self.assertIs(result.claim_validity, ClaimValidity.REFUTED)

    def test_thin_evidence_is_inconclusive_not_refuted_and_not_verified(self):
        unreadable = verify(None, provenance=EvidenceProvenance.INDEPENDENT_CONFIRMED, endpoint_key=ENDPOINT)
        self.assertIsNot(unreadable.verdict, Verdict.VERIFIED)
        self.assertIsNot(unreadable.verdict, Verdict.REFUTED)
        unknown = verify(METRICS, signature="made_up", provenance=EvidenceProvenance.INDEPENDENT_CONFIRMED,
                         endpoint_key=ENDPOINT)
        self.assertIs(unknown.claim_validity, ClaimValidity.INCONCLUSIVE)
        self.assertIs(unknown.verdict, Verdict.INCONCLUSIVE)
        missing = verify(METRICS, parameters={}, provenance=EvidenceProvenance.INDEPENDENT_CONFIRMED, endpoint_key=ENDPOINT)
        self.assertIs(missing.verdict, Verdict.INCONCLUSIVE)

    def test_a_marker_in_the_body_alone_does_not_verify(self):
        # An agent-chosen marker that appears in the body supports the claim at most; the verdict still needs independence.
        result = RuleBasedVerifier(Reader(HEALTH)).verify(finding(claim_type="http_body_contains",
                                                                   parameters={"marker": "ok"}))
        self.assertIs(result.claim_validity, ClaimValidity.SUPPORTED)
        self.assertIs(result.verdict, Verdict.INCONCLUSIVE)

    def test_evidence_from_another_endpoint_does_not_verify(self):
        result = verify(METRICS, provenance=EvidenceProvenance.INDEPENDENT_CONFIRMED,
                        endpoint_key="endpoint:http://target.test/other")
        self.assertIsNot(result.verdict, Verdict.VERIFIED)


if __name__ == "__main__":
    unittest.main()
