import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tempera.agent.action_boundary import (
    ActionBoundary,
    ActionScope,
    HttpAction,
    RawResponse,
)
from tempera.decision.models import DecisionOutcome
from tempera.restraint.impact_policy import ImpactPolicy, assess_action


class _Store:
    def __init__(self):
        self.finished = []

    def worker_still_active(self, *args, **kwargs):
        return True

    def show(self, *args, **kwargs):
        return {"deadline_at": None}

    def reserve_action(self, *args, **kwargs):
        return True

    def has_action_attempt(self, *args, **kwargs):
        return False

    def action_still_active(self, *args, **kwargs):
        return True

    def finish_action(self, *args, **kwargs):
        self.finished.append(kwargs)
        return True


class _ExplodingFilter:
    def filter(self, *args, **kwargs):
        raise RuntimeError("filter unavailable")


class ResponseFilterSafetyTests(unittest.TestCase):
    def test_filter_failure_discards_raw_body(self):
        store = _Store()
        boundary = ActionBoundary(
            store,
            ActionScope(("target.test",), ("http",), (80,)),
            _ExplodingFilter(),
            lambda action: RawResponse(200, "text/plain", b"SECRET-TOKEN"),
        )
        boundary.scope_guard.evaluate = lambda *args: SimpleNamespace(
            outcome=DecisionOutcome.ALLOW,
        )
        boundary.restraint.decide = lambda *args: SimpleNamespace(
            outcome=DecisionOutcome.ALLOW,
        )
        with patch("tempera.agent.action_boundary.AssetStore") as assets, \
             patch("tempera.agent.intercept.review_action", return_value=("allow", None)):
            assets.return_value.action_in_scope.return_value = True
            outcome = boundary.execute(
                1, 2, "worker", HttpAction("GET", "http://target.test/", "test"),
            )

        self.assertEqual(outcome.status, "filter_failed")
        self.assertIsNone(outcome.body)
        self.assertEqual(outcome.filter_error, "filter_internal_error")
        self.assertEqual(store.finished[0]["status"], "filter_failed")

    def test_impact_policy_does_not_trust_may_modify_state_alone(self):
        policy = ImpactPolicy.from_dict({
            "data_integrity": {"decision": "deny", "paths": ["/records"]},
        })
        action = HttpAction("POST", "http://target.test/records", "check record handling",
                            may_modify_state=False, body_kind="json", body={"id": "fixture"})
        assessment = assess_action(policy, action)
        self.assertEqual(assessment.categories, ("data_integrity",))
        self.assertEqual(assessment.decision, "deny")

    def test_general_state_changing_request_never_uses_destructive_scope_as_implicit_approval(self):
        store = _Store()
        transport_called = []
        boundary = ActionBoundary(
            store,
            ActionScope(("target.test",), ("http",), (80,), destructive_actions=True),
            _ExplodingFilter(),
            lambda action: transport_called.append(action) or RawResponse(200, "text/plain", b"ok"),
        )
        boundary.scope_guard.evaluate = lambda *args: SimpleNamespace(outcome=DecisionOutcome.ALLOW)
        boundary.restraint.decide = lambda *args: SimpleNamespace(outcome=DecisionOutcome.ALLOW)
        with patch("tempera.agent.action_boundary.AssetStore") as assets, \
             patch("tempera.agent.intercept.review_action", return_value=("ask", 11)):
            assets.return_value.action_in_scope.return_value = True
            outcome = boundary.execute(
                1, 2, "worker", HttpAction("PUT", "http://target.test/fixture", "update fixture",
                                              may_modify_state=False, body_kind="json", body={"x": 1}),
            )
        self.assertEqual(outcome.status, "approval_required")
        self.assertFalse(transport_called)

    def test_impact_policy_blocks_before_transport(self):
        store = _Store()
        transport_called = []
        boundary = ActionBoundary(
            store,
            ActionScope(("target.test",), ("http",), (80,),
                        impact_policy=ImpactPolicy.from_dict({
                            "data_integrity": {"decision": "deny", "paths": ["/records"]},
                        })),
            _ExplodingFilter(),
            lambda action: transport_called.append(action) or RawResponse(200, "text/plain", b"SECRET"),
        )
        boundary.scope_guard.evaluate = lambda *args: SimpleNamespace(outcome=DecisionOutcome.ALLOW)
        boundary.restraint.decide = lambda *args: SimpleNamespace(outcome=DecisionOutcome.ALLOW)
        with patch("tempera.agent.action_boundary.AssetStore") as assets:
            assets.return_value.action_in_scope.return_value = True
            outcome = boundary.execute(
                1, 2, "worker",
                HttpAction("POST", "http://target.test/records", "record proof",
                           may_modify_state=False, body_kind="json", body={"id": "fixture"}),
            )
        self.assertEqual(outcome.status, "denied")
        self.assertEqual(outcome.impact_categories, ("data_integrity",))
        self.assertFalse(transport_called)

    def test_unimplemented_impact_category_fails_closed(self):
        policy = ImpactPolicy.from_dict({
            "service_availability": {"decision": "allow"},
        })
        assessment = assess_action(policy, HttpAction("GET", "http://target.test/", "read"))
        self.assertEqual(assessment.decision, "require_approval")
        self.assertIn("service_availability", assessment.categories)


if __name__ == "__main__":
    unittest.main()
