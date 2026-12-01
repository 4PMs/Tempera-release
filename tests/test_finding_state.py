import unittest

from tempera.verification import FindingState, state_for_verdict, validate_finding_transition


class FindingStateTransitions(unittest.TestCase):
    def test_legacy_keeps_direct_confirmation(self):
        validate_finding_transition("pending", "confirmed", "legacy")
        validate_finding_transition("pending", "confirmed", "shadow")

    def test_enforced_requires_verification_step(self):
        with self.assertRaises(ValueError):
            validate_finding_transition("pending", "confirmed", "enforced")
        validate_finding_transition("pending", "in_progress", "enforced")
        validate_finding_transition("in_progress", "confirmed", "enforced")

    def test_inconclusive_can_be_rechecked(self):
        validate_finding_transition("in_progress", "inconclusive", "enforced")
        validate_finding_transition("inconclusive", "in_progress", "enforced")

    def test_terminal_rejection_cannot_be_confirmed(self):
        with self.assertRaises(ValueError):
            validate_finding_transition("rejected", "confirmed", "enforced")

    def test_states_are_stable_strings(self):
        self.assertEqual(FindingState.CONFIRMED.value, "confirmed")

    def test_verdict_mapping_is_explicit(self):
        self.assertEqual(state_for_verdict("verified"), FindingState.CONFIRMED)
        self.assertEqual(state_for_verdict("rejected"), FindingState.REJECTED)
        self.assertEqual(state_for_verdict("inconclusive"), FindingState.INCONCLUSIVE)
        with self.assertRaises(ValueError):
            state_for_verdict("maybe")


if __name__ == "__main__":
    unittest.main()
