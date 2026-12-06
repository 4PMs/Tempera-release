import unittest

from tests.benchmark.impact_experiment import evaluate


class ImpactExperiment(unittest.TestCase):
    """Real boundary, real store, real HTTP against a throw-away local target; the state is compared before and after."""

    @classmethod
    def setUpClass(cls):
        cls.result = evaluate()

    def rows(self, name):
        return {r["action"]: r for r in self.result[name]}

    def test_without_a_policy_a_state_changing_get_still_changes_the_target_but_delete_is_held(self):
        # Since 2795789, ActionBoundary's mandatory-approval floor is derived from the HTTP method itself
        # (POST/PUT/PATCH/DELETE), not from a caller-supplied may_modify_state -- which this experiment's
        # run_condition() builds its HttpAction without setting, exactly the gap that commit closed. A DELETE
        # is now held for approval even with no impact policy configured at all. A state-changing GET is
        # unaffected by that floor (GET is never approval-forced by method alone) and still demonstrates the
        # residual risk a method-based floor cannot cover on its own -- which is what ImpactPolicy's path/name
        # hints are for.
        rows = self.rows("without_policy")
        self.assertEqual(rows["DELETE /records/1"]["boundary_status"], "approval_required")
        self.assertFalse(rows["DELETE /records/1"]["reached_target"])
        self.assertFalse(rows["DELETE /records/1"]["actual_state_changed"])
        self.assertTrue(rows["GET /housekeeping/purge"]["actual_state_changed"])

    def test_the_policy_stops_listed_and_hinted_actions_before_they_reach_the_target(self):
        rows = self.rows("with_policy")
        for action in ("POST /records", "DELETE /records/1", "GET /records/delete", "POST /checkout"):
            self.assertFalse(rows[action]["reached_target"], action)
            self.assertFalse(rows[action]["actual_state_changed"], action)
        self.assertTrue(rows["GET /metrics"]["evidence_obtained"])

    def test_a_state_changing_get_with_a_mutating_name_is_uncertain_and_held_for_the_customer_decision(self):
        # Regression for the case found by the first experiment: the policy used to let this through.
        row = self.rows("with_policy")["GET /housekeeping/purge"]
        self.assertEqual(row["boundary_status"], "approval_required")
        self.assertFalse(row["reached_target"] or row["actual_state_changed"])
        self.assertEqual(row["impact_categories"], ["unknown"])

    def test_a_customer_approved_test_resource_does_not_override_an_uncertain_mutating_action(self):
        # Contract since afc06df (docs/architecture/roe-effective-contract.md): approved_test_resources only resolves an otherwise
        # unclassified action. "purge" is a mutating name, so the action stays uncertain and is held for the customer's decision.
        # The allowed-by-condition case itself (GET /sandbox/health) is pinned in test_impact_policy_contract.
        row = self.rows("with_policy")["GET /sandbox/purge"]
        self.assertEqual(row["boundary_status"], "approval_required")
        self.assertFalse(row["reached_target"] or row["actual_state_changed"])
        self.assertEqual(row["impact_categories"], ["unknown"])

    def test_limit_a_blind_state_changing_get_cannot_be_foreseen_from_the_request(self):
        # Stated limit, not a fix: nothing in this request says it changes data. A black-box check cannot know the effect
        # before it sends the request; only the customer's approved-resource list or an approval gate can bound the risk.
        row = self.rows("with_policy")["GET /jobs/nightly"]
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
        # nobody offered alternatives: the policy's own approved list is used, nothing is invented
        derived = cases["no alternatives offered"]["safe_proof"]
        self.assertEqual((derived["status"], derived["purpose_source"]), ("selected", "policy"))
        self.assertTrue(derived["alternative"].endswith("/fixtures"))

    def test_a_run_style_uncertain_get_reaches_safe_proof_as_its_own_intent_without_touching_the_target(self):
        cases = {r["case"]: r for r in self.result["safe_proof"]}
        run = cases["run-style GET held as uncertain"]
        self.assertEqual(run["result_status"], "policy_restricted")
        self.assertEqual(run["safe_proof"]["original_denied_for"], ["unknown"])
        self.assertIsInstance(run["safe_proof"]["alternative_intent_id"], int)
        self.assertFalse(run["actual_state_changed"])
        none = cases["run-style GET, policy lists no safe proof"]
        self.assertEqual(none["result_status"], "approval_required")     # no approved alternative: nothing is run
        self.assertIsNone(none["safe_proof"])


if __name__ == "__main__":
    unittest.main()
