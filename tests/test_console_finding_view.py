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
        self.assertEqual(item["verification_state"], "verified")
        self.assertTrue(item["independent_verification"])
        self.assertEqual(item["evidence_refs"], ["agent:1", "a" * 64, "b" * 64])
        self.assertEqual(result["shadow"], {"available": True, "counts_as_confirmed": False})

    def test_missing_measurements_are_not_zero(self):
        result = build(run_id="run-2", weaknesses=[{"id": "CWE-200", "state": "candidate"}],
                       verification={}, integrity={})
        item = result["items"][0]
        self.assertEqual(item["verification_state"], "not_verified")
        self.assertIsNone(item["claim_validity"])
        self.assertIsNone(item["actual_impact"])
        self.assertFalse(item["independent_verification"])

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
