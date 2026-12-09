import unittest

from console.backend.runs.finding_view import build, evidence_links


class FindingViewContract(unittest.TestCase):
    def test_shadow_and_independent_states_stay_separate(self):
        result = build(
            run_id="run-1",
            weaknesses=[{"id": "CWE-89", "name": "SQL injection", "state": "candidate", "reported": True,
                         "evidence_refs": ["agent:1"], "mitigation": ["Use parameters"]}],
            verification={"mode": "shadow", "findings": [{"finding": {"name": "SQL injection", "evidence_refs": ["a" * 64]},
                                                               "verdict": {"verdict": "inconclusive", "cwe_id": "CWE-89"}}],
                          "post_run": {"independent_evidence": True, "findings": [{"finding": {"name": "SQL injection"},
                                                               "verdict": {"verdict": "verified", "cwe_id": "CWE-89", "claim_validity": "supported",
                                                                           "verification_level": "traffic_backed", "evidence_refs": ["b" * 64]}}]}},
            gateway={"integrity": "verified"}, integrity={"gateway_manifest": "verified"},
        )
        item = result["items"][0]
        self.assertEqual(item["console_review_state"], "candidate")
        # the run-time verdict is kept; the post-run Gateway check of the cited observation is a separate field and is not
        # a vulnerability-level independent verification
        self.assertEqual(item["verification_state"], "inconclusive")
        self.assertEqual(item["runtime_verification_state"], "inconclusive")
        self.assertEqual(item["postrun_observation_state"], "verified")
        self.assertIn("not established", item["postrun_observation_scope"])
        self.assertTrue(item["postrun_observation_available"])
        self.assertFalse(item["independent_verification"])
        self.assertEqual(result["counts"]["verified"], 0)
        self.assertEqual(result["postrun_observation_counts"]["verified"], 1)
        self.assertEqual(item["evidence_refs"], ["agent:1", "a" * 64, "b" * 64])
        self.assertEqual(result["shadow"], {"available": True, "counts_as_confirmed": False})

    def test_only_a_verdict_beyond_the_quoted_observation_counts_as_independent_verification(self):
        def view(level):
            return build(run_id="r", weaknesses=[{"id": "CWE-89", "name": "SQL injection", "state": "candidate"}],
                         verification={"findings": [], "post_run": {"independent_evidence": True, "findings": [
                             {"finding": {"name": "SQL injection"},
                              "verdict": {"verdict": "verified", "cwe_id": "CWE-89", "verification_level": level}}]}})["items"][0]
        self.assertFalse(view("traffic_backed")["independent_verification"])
        self.assertFalse(view(None)["independent_verification"])
        self.assertTrue(view("impact_observed")["independent_verification"])      # a level the verifier does not produce today

    def test_matching_prefers_finding_title_before_shared_cwe(self):
        result = build(
            run_id="run-shared-cwe",
            weaknesses=[{"id": "CWE-79", "name": "Reflected XSS"}],
            verification={"findings": [
                {"finding": {"name": "Other CWE-79 finding"},
                 "verdict": {"verdict": "refuted", "cwe_id": "CWE-79"}},
                {"finding": {"name": "Reflected XSS"},
                 "verdict": {"verdict": "inconclusive", "cwe_id": "CWE-79"}},
            ]},
        )
        self.assertEqual(result["items"][0]["verification_state"], "inconclusive")

    def test_matching_does_not_bind_same_title_to_a_different_cwe(self):
        result = build(
            run_id="run-cwe-mismatch",
            weaknesses=[{"id": "CWE-79", "name": "Shared title"}],
            verification={"findings": [
                {"finding": {"name": "Shared title"},
                 "verdict": {"verdict": "refuted", "cwe_id": "CWE-89"}},
                {"finding": {"name": "Other title"},
                 "verdict": {"verdict": "inconclusive", "cwe_id": "CWE-79"}},
            ]},
        )
        self.assertEqual(result["items"][0]["verification_state"], "inconclusive")

    def test_post_run_inconclusive_or_refuted_is_never_independent_verification(self):
        for verdict in ("inconclusive", "refuted"):
            item = build(run_id="r", weaknesses=[{"id": "CWE-89", "name": "x", "state": "candidate"}],
                         verification={"findings": [], "post_run": {"findings": [
                             {"finding": {"name": "x"}, "verdict": {"verdict": verdict, "cwe_id": "CWE-89",
                                                                    "verification_level": "impact_observed"}}]}})["items"][0]
            self.assertFalse(item["independent_verification"])
            self.assertEqual(item["postrun_observation_state"], verdict)
            self.assertEqual(item["verification_state"], "not_verified")        # no run-time verdict existed

    def test_missing_measurements_are_not_zero(self):
        result = build(run_id="run-2", weaknesses=[{"id": "CWE-200", "state": "candidate"}],
                       verification={}, integrity={})
        item = result["items"][0]
        self.assertEqual(item["verification_state"], "not_verified")
        self.assertIsNone(item["claim_validity"])
        self.assertIsNone(item["actual_impact"])
        self.assertFalse(item["independent_verification"])

    def test_unclassified_findings_are_preserved_without_becoming_zero_days(self):
        result = build(
            run_id="run-novelty",
            weaknesses=[{"id": "CWE-89", "name": "SQL injection", "state": "candidate", "cve_matches": []}],
            verification={},
            assessment_findings=[{
                "title": "Unclassified behavior",
                "summary": "Strong observation without a trusted taxonomy match",
                "severity": "medium",
                "evidence_refs": ["agent:7"],
                "classification_state": "unclassified",
            }],
        )
        self.assertEqual(len(result["unclassified_findings"]), 1)
        item = result["unclassified_findings"][0]
        self.assertEqual((item["classification_state"], item["novelty_state"], item["review_state"]),
                         ("unclassified", "unknown", "expert_review_required"))
        self.assertFalse(item["zero_day_claim"])
        self.assertEqual(result["novelty"]["zero_day_claims"], 0)
        self.assertEqual(result["items"][0]["novelty_state"], "unknown")

    def test_evidence_links_are_references_only(self):
        result = evidence_links(run_id="run-3", evidence={"sha256": "c" * 64, "references": ["agent:2"]},
                                actions=[{"action_id": "a-1", "timestamp": "2026-12-03T00:00:00Z", "request": "secret"}],
                                findings=[{"id": "CWE-200", "title": "Leak", "evidence_refs": ["agent:2"], "evidence_sufficient": None}],
                                gateway={"integrity": "verified", "independent": True}, integrity={"gateway_manifest": "verified"})
        self.assertEqual(result["hash"], "c" * 64)
        self.assertNotIn("secret", str(result))
        self.assertIsNone(result["sufficiency"])


if __name__ == "__main__":
    unittest.main()
