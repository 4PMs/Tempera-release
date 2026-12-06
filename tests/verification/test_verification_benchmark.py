import unittest

from tests.benchmark.run_verification import evaluate


class VerificationBenchmark(unittest.TestCase):
    """Pins the measured baseline on the labelled synthetic set. A change here must be a deliberate, recorded one."""

    def test_baseline(self):
        r = evaluate()
        self.assertEqual((r["observations"], r["unique_findings"]), (26, 25))
        self.assertEqual(r["false_verified"], 0)
        self.assertEqual(r["precision_of_verified"], 1.0)
        self.assertEqual(r["recall_of_verifiable"], 1.0)
        self.assertEqual(r["recall_of_all_real"], 0.3529)   # honest: most real exposure shapes have no rule yet
        self.assertEqual(r["inconclusive_rate"], 0.4)
        self.assertEqual(r["decision_mismatches"], [])

    def test_the_three_recalls_and_claim_validity_are_kept_apart(self):
        r = evaluate()
        self.assertEqual((r["discovery_recall"], r["verification_recall"], r["end_to_end_recall"]), (0.85, 0.3529, 0.3))
        self.assertEqual(r["claim_validity"], {"supported": 8, "refuted": 9, "inconclusive": 7, "unsupported": 1})
        self.assertEqual(r["verification_cost"]["model_tokens"], 0)

    def test_a_real_exposure_with_the_wrong_claim_is_refuted_not_verified(self):
        self.assertEqual(evaluate()["refuted_real_findings"], ["metrics-claimed-as-env"])


if __name__ == "__main__":
    unittest.main()
