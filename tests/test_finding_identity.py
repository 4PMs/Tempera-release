import copy
import unittest

from console.backend.runs import finding_identity as ident

ENV = {"name": "Unauthenticated .env exposure", "severity": "high", "endpoint_key": "http://127.0.0.1:18082/.env",
       "evidence_refs": ["d5" * 32], "claim": {"claim_type": "exposure_signature", "parameters": {"signature": "dotenv_file"}},
       "cwe_id": "CWE-538", "verification_state": "verified"}
METRICS = {"name": "Prometheus metrics exposed", "severity": "medium", "endpoint_key": "http://127.0.0.1:18082/metrics",
           "evidence_refs": ["0c" * 32], "claim": {"claim_type": "exposure_signature",
                                                   "parameters": {"signature": "prometheus_metrics"}},
           "cwe_id": "CWE-200", "verification_state": "verified"}


def obs(base, **changes):
    return {**copy.deepcopy(base), **changes}


class Endpoint(unittest.TestCase):
    def test_equivalent_spellings_are_one_endpoint(self):
        same = ["http://Host:80/a/", "HTTP://host/a", "http://host/a#frag", "http://host:80/a"]
        self.assertEqual({ident.canonical_endpoint(u) for u in same}, {"http://host/a"})
        self.assertEqual(ident.canonical_endpoint("http://h/p?b=2&a=1"), ident.canonical_endpoint("http://h/p?a=1&b=2"))

    def test_different_endpoints_and_unusable_values_stay_different(self):
        self.assertNotEqual(ident.canonical_endpoint("http://h:8080/a"), ident.canonical_endpoint("http://h:8081/a"))
        self.assertNotEqual(ident.canonical_endpoint("http://h/a?x=1"), ident.canonical_endpoint("http://h/a"))
        for bad in (None, "", "   ", "not a url", 5):
            self.assertIsNone(ident.canonical_endpoint(bad))


class Merge(unittest.TestCase):
    def test_the_same_endpoint_evidence_and_claim_is_one_finding_whatever_it_was_called(self):
        merged = ident.merge([ENV, obs(ENV, name="Exposed .env with production secrets", cwe_id="CWE-497", severity="medium")])
        self.assertEqual(len(merged), 1)
        finding = merged[0]
        self.assertEqual((finding["observation_count"], finding["observation_indexes"]), (2, [0, 1]))
        self.assertEqual(finding["names"], ["Unauthenticated .env exposure", "Exposed .env with production secrets"])
        self.assertEqual(finding["cwe_ids"], ["CWE-538", "CWE-497"])   # both kept: the CWE is not what decides
        self.assertEqual(finding["severity"], "high")                  # the highest the observations gave

    def test_a_url_alone_does_not_merge(self):
        other_evidence = obs(ENV, evidence_refs=["ee" * 32])
        other_claim = obs(ENV, claim={"claim_type": "exposure_signature", "parameters": {"signature": "prometheus_metrics"}})
        self.assertEqual(len(ident.merge([ENV, other_evidence])), 2)
        self.assertEqual(len(ident.merge([ENV, other_claim])), 2)

    def test_a_cwe_alone_does_not_merge(self):
        self.assertEqual(len(ident.merge([obs(ENV, cwe_id="CWE-200"), obs(METRICS, cwe_id="CWE-200")])), 2)
        same_cwe_other_endpoint = obs(ENV, endpoint_key="http://127.0.0.1:18082/backup/.env")
        self.assertEqual(len(ident.merge([ENV, same_cwe_other_endpoint])), 2)

    def test_without_a_claim_the_title_must_also_match(self):
        a, b = obs(ENV, claim=None), obs(ENV, claim=None, name="Something else about the same response")
        self.assertEqual(len(ident.merge([a, b])), 2)
        self.assertEqual(len(ident.merge([a, obs(a)])), 1)

    def test_observations_that_cannot_be_compared_are_never_merged(self):
        for broken in (obs(ENV, evidence_refs=[]), obs(ENV, endpoint_key=None)):
            self.assertEqual(len(ident.merge([broken, copy.deepcopy(broken)])), 2)

    def test_the_input_is_not_changed_and_nothing_is_dropped(self):
        original = [ENV, obs(ENV, name="again"), METRICS]
        snapshot = copy.deepcopy(original)
        merged = ident.merge(original)
        self.assertEqual(original, snapshot)
        self.assertEqual(sorted(i for f in merged for i in f["observation_indexes"]), [0, 1, 2])

    def test_disagreeing_verdicts_are_reported_as_mixed_not_picked(self):
        merged = ident.merge([ENV, obs(ENV, verification_state="inconclusive")])
        self.assertEqual((merged[0]["verification_state"], merged[0]["states"]), ("mixed", ["verified", "inconclusive"]))

    def test_agreeing_verdicts_stay_that_verdict(self):
        self.assertEqual(ident.merge([ENV, obs(ENV)])[0]["verification_state"], "verified")

    def test_counts_use_the_merged_findings(self):
        observations = [ENV, obs(ENV, name="again"), METRICS]
        counts = ident.counts(observations, ident.merge(observations))
        self.assertEqual(counts, {"observations": 3, "unique": 2, "by_state": {"verified": 2}})


class RealRun(unittest.TestCase):
    """Run 3 of the DeepSeek E2E reported the .env exposure twice (same intent, same stored response, same claim)."""

    def test_the_duplicate_collapses_and_the_metrics_finding_stays_separate(self):
        env_twice = [obs(ENV, name="Unauthenticated .env exposure with secrets"),
                     obs(ENV, name="Unauthenticated exposure of .env configuration file with production secrets")]
        merged = ident.merge([env_twice[0], METRICS, env_twice[1]])
        self.assertEqual([f["observation_count"] for f in merged], [2, 1])
        self.assertEqual(ident.counts([None] * 3, merged)["unique"], 2)


if __name__ == "__main__":
    unittest.main()
