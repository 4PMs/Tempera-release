import unittest

from console.backend.runs.agent_findings import build_assessment
from console.backend.reporting.report import ReportDoc, derive, seed


class NovelFindingContract(unittest.TestCase):
    def test_incomplete_run_gets_an_inconclusive_assessment_without_a_false_finding(self):
        assessment, _ = build_assessment(
            [], [], conclusion="inconclusive", termination_reason="safety_step_limit"
        )
        self.assertEqual(assessment["conclusion"], "inconclusive")
        self.assertEqual(assessment["findings"], [])
        self.assertIn("termination_reason=safety_step_limit", assessment["limitations"])

    def test_unknown_cwe_stays_in_assessment_as_unclassified(self):
        assessment, _ = build_assessment(
            [{"name": "Unclassified behavior", "cwe_id": "CWE-9999", "summary": "evidence"}],
            [{"event": "finding", "finding": {"name": "Unclassified behavior"}}],
        )
        self.assertEqual(len(assessment["findings"]), 1)
        finding = assessment["findings"][0]
        self.assertEqual(finding["classification_state"], "unclassified")
        self.assertNotIn("cwe_id", finding)

    def test_missing_cwe_is_not_a_novelty_claim(self):
        assessment, _ = build_assessment(
            [{"name": "Possible new issue", "summary": "weak evidence"}],
            [{"event": "finding", "finding": {"name": "Possible new issue"}}],
        )
        finding = assessment["findings"][0]
        self.assertEqual(finding["classification_state"], "unclassified")
        self.assertNotIn("zero_day", finding)

    def test_report_keeps_unclassified_findings_separate_from_weaknesses(self):
        derived = derive(
            {"assessment": {"findings": [{
                "title": "Possible new issue",
                "classification_state": "unclassified",
                "evidence_refs": ["agent:1"],
            }]}},
            {},
            {"weaknesses": [], "techniques": []},
            [],
            ReportDoc(),
        )
        self.assertEqual(derived["assessment"]["unclassified_findings"][0]["novelty_state"], "unknown")
        self.assertEqual(derived["assessment"]["unclassified_findings"][0]["review_state"], "expert_review_required")

    def test_report_seed_uses_finished_assessment_in_its_summary(self):
        doc = seed(
            {"run_id": "finished", "started_at": "2026-12-10T00:00:00Z", "assessment": {
                "summary": "The assessment completed.",
                "limitations": ["Impact was not measured."],
                "recommendations": ["Review the exposed endpoint."],
                "findings": [{"title": "Exposed configuration", "summary": "A sensitive configuration was reachable.", "evidence_refs": ["agent:1"]}],
            }},
            {"target_url": "https://example.test"},
            {"finished_at": "2026-12-10T00:01:00Z"},
            {"weaknesses": [], "techniques": []},
            [],
        )
        self.assertIn("The assessment completed.", doc.executive_summary)
        self.assertIn("Impact was not measured.", doc.executive_summary)
        self.assertIn("Review the exposed endpoint.", doc.executive_summary)
        self.assertEqual(len(doc.findings), 1)
        self.assertEqual(doc.findings[0].title, "Exposed configuration")
        self.assertIn("Review the exposed endpoint.", doc.findings[0].recommendation)


if __name__ == "__main__":
    unittest.main()
