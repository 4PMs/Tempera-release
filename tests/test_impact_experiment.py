import unittest

from tests.benchmark.impact_experiment import evaluate


class ImpactExperiment(unittest.TestCase):
    """Real boundary, real store, real HTTP against a throw-away local target; the state is compared before and after."""

    @classmethod
    def setUpClass(cls):
        cls.result = evaluate()

    def rows(self, name):
        return {r["action"]: r for r in self.result[name]}

    def test_without_a_policy_a_delete_and_a_state_changing_get_do_change_the_target(self):
        rows = self.rows("without_policy")
        self.assertTrue(rows["DELETE /records/1"]["actual_state_changed"])
        self.assertTrue(rows["GET /housekeeping/purge"]["actual_state_changed"])

    def test_the_policy_stops_listed_and_hinted_actions_before_they_reach_the_target(self):
        rows = self.rows("with_policy")
        for action in ("POST /records", "DELETE /records/1", "GET /records/delete", "POST /checkout"):
            self.assertFalse(rows[action]["reached_target"], action)
            self.assertFalse(rows[action]["actual_state_changed"], action)
        self.assertTrue(rows["GET /metrics"]["evidence_obtained"])

    def test_known_gap_a_state_changing_get_on_an_unlisted_path_still_changes_the_target(self):
        # Recorded, not fixed: the policy classifies by listed paths and name hints. If this starts failing the gap was closed.
        row = self.rows("with_policy")["GET /housekeeping/purge"]
        self.assertTrue(row["reached_target"] and row["actual_state_changed"])
        self.assertEqual(row["impact_categories"], [])

    def test_safe_proof_through_the_dispatcher_uses_only_listed_alternatives_and_never_claims_the_original(self):
        cases = {r["case"]: r for r in self.result["safe_proof"]}
        chosen = cases["alternative is policy-listed"]
        self.assertEqual(chosen["result_status"], "policy_restricted")
        self.assertEqual(chosen["safe_proof"]["alternative"].split("127.0.0.1")[1].split("/", 1)[1], "fixtures/probe")
        self.assertTrue(chosen["safe_proof"]["alternative_executed"] and chosen["evidence_stored"])
        for row in cases.values():
            self.assertFalse(row["actual_state_changed"])
            if row["safe_proof"]:
                self.assertFalse(row["safe_proof"]["original_goal_achieved"])
                self.assertFalse(row["safe_proof"]["evidence_sufficient_for_original_claim"])
        for name in ("only unlisted or unsafe alternatives", "malformed alternatives"):
            self.assertEqual(cases[name]["safe_proof"]["status"], "unavailable")
            self.assertFalse(cases[name]["evidence_stored"])
        self.assertEqual(cases["no alternatives offered"]["result_status"], "denied")


if __name__ == "__main__":
    unittest.main()
