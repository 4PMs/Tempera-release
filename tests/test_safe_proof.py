import unittest

from tempera.agent.action_boundary import HttpAction
from tempera.decision.models import DecisionOutcome, DecisionRecord, DecisionStage
from tempera.restraint.impact_policy import ImpactPolicy
from tempera.verification import SafeProofEngine


def decision(outcome):
    return DecisionRecord(
        stage=DecisionStage.RESTRAINT, outcome=outcome, actor="test",
        reason="test decision",
    )


class SafeProofTests(unittest.TestCase):
    def test_selects_only_approved_candidate_after_boundary_recheck(self):
        policy = ImpactPolicy.from_dict({
            "safe_proof": {"methods": ["GET"], "resources": ["/fixtures"],
                           "techniques": ["verify exposure"]},
        })
        rejected = HttpAction("GET", "http://target.test/admin", "safe proof")
        approved = HttpAction("GET", "http://target.test/fixtures/probe", "safe proof")
        checked = []
        result = SafeProofEngine(policy).select(
            purpose="verify exposure", original_action="POST /admin",
            candidates=(rejected, approved),
            authorize=lambda action: checked.append(action) or decision(DecisionOutcome.ALLOW),
        )
        self.assertEqual(result.status, "selected")
        self.assertIs(result.selected_action, approved)
        self.assertEqual(checked, [approved])

    def test_candidate_requiring_approval_is_not_auto_executed(self):
        policy = ImpactPolicy.from_dict({
            "safe_proof": {"methods": ["GET"], "resources": ["/fixtures"],
                           "techniques": ["verify exposure"]},
        })
        action = HttpAction("GET", "http://target.test/fixtures/probe", "safe proof")
        result = SafeProofEngine(policy).select(
            purpose="verify exposure", original_action="POST /admin",
            candidates=(action,),
            authorize=lambda candidate: decision(DecisionOutcome.REQUIRE_APPROVAL),
        )
        self.assertEqual(result.status, "requires_approval")
        self.assertEqual(result.policy_decision, "require_approval")

    def test_no_policy_or_candidate_is_safe_unavailable(self):
        action = HttpAction("GET", "http://target.test/fixtures/probe", "safe proof")
        result = SafeProofEngine(None).select(
            purpose="verify exposure", original_action="POST /admin",
            candidates=(action,), authorize=lambda candidate: decision(DecisionOutcome.ALLOW),
        )
        self.assertEqual(result.status, "unavailable")


if __name__ == "__main__":
    unittest.main()
