"""A ScopeGuard/RoE denial must stay distinguishable from a dedup reservation miss or a paused/stopped run.

Regression for the CVE-2024-3495 evaluation Run, where ActionBoundary.execute's `duplicate` and
`task_unavailable` outcomes were classified as `policy_blocked` alongside genuine `denied`/`approval_required`
decisions, and the DecisionRecord's own reason (why ScopeGuard or RoE actually refused the action) was discarded
before it ever reached a stored observation -- a human reading the result had to reconstruct the real cause from
raw model transcripts instead of the record itself.
"""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tempera.agent.action_boundary import ActionBoundary, ActionScope, HttpAction, RawResponse
from tempera.decision.models import DecisionOutcome, DecisionRecord, DecisionStage


class _Store:
    def __init__(self, *, has_prior_attempt: bool = False, can_reserve: bool = True):
        self.has_prior_attempt = has_prior_attempt
        self.can_reserve = can_reserve

    def worker_still_active(self, *args, **kwargs):
        return True

    def show(self, *args, **kwargs):
        return {"deadline_at": None}

    def reserve_action(self, *args, **kwargs):
        return self.can_reserve

    def has_action_attempt(self, *args, **kwargs):
        return self.has_prior_attempt

    def action_still_active(self, *args, **kwargs):
        return True

    def finish_action(self, *args, **kwargs):
        return True


def _action():
    return HttpAction("GET", "http://target.test/outputs/..%2f..%2fetc%2fpasswd", "probe")


class ActionOutcomeClassificationTests(unittest.TestCase):
    def test_a_scope_guard_denial_carries_its_own_reason(self):
        store = _Store()
        boundary = ActionBoundary(store, ActionScope(("target.test",), ("http",), (80,)),
                                  SimpleNamespace(filter=lambda *a, **k: (b"", False)),
                                  lambda action: None)
        boundary.scope_guard.evaluate = lambda *args: DecisionRecord(
            stage=DecisionStage.SCOPE, outcome=DecisionOutcome.DENY, actor="scope_guard",
            reason="HTTP path normalization prevents exact operator scope review.",
            policy_ref="operator_scope_path",
        )
        outcome = boundary.execute(1, 1, "w1", _action())
        self.assertEqual(outcome.status, "denied")
        self.assertEqual(outcome.policy_ref, "operator_scope_path")
        self.assertEqual(outcome.policy_reason, "HTTP path normalization prevents exact operator scope review.")

    def test_a_duplicate_attempt_is_not_a_policy_decision(self):
        store = _Store(has_prior_attempt=True, can_reserve=False)
        boundary = ActionBoundary(store, ActionScope(("target.test",), ("http",), (80,)),
                                  SimpleNamespace(filter=lambda *a, **k: (b"", False)),
                                  lambda action: None)
        boundary.scope_guard.evaluate = lambda *args: SimpleNamespace(outcome=DecisionOutcome.ALLOW)
        boundary.restraint.decide = lambda *args: SimpleNamespace(outcome=DecisionOutcome.ALLOW)
        with patch("tempera.agent.action_boundary.AssetStore") as assets, \
             patch("tempera.agent.intercept.review_action", return_value=("allow", None)):
            assets.return_value.action_in_scope.return_value = True
            outcome = boundary.execute(1, 1, "w1", _action())
        self.assertEqual(outcome.status, "duplicate")
        self.assertIsNone(outcome.policy_ref)
        self.assertIsNone(outcome.policy_reason)

    def test_a_paused_run_racing_the_reservation_is_not_a_policy_decision(self):
        store = _Store(has_prior_attempt=False, can_reserve=False)
        boundary = ActionBoundary(store, ActionScope(("target.test",), ("http",), (80,)),
                                  SimpleNamespace(filter=lambda *a, **k: (b"", False)),
                                  lambda action: None)
        boundary.scope_guard.evaluate = lambda *args: SimpleNamespace(outcome=DecisionOutcome.ALLOW)
        boundary.restraint.decide = lambda *args: SimpleNamespace(outcome=DecisionOutcome.ALLOW)
        with patch("tempera.agent.action_boundary.AssetStore") as assets, \
             patch("tempera.agent.intercept.review_action", return_value=("allow", None)):
            assets.return_value.action_in_scope.return_value = True
            outcome = boundary.execute(1, 1, "w1", _action())
        self.assertEqual(outcome.status, "task_unavailable")
        self.assertIsNone(outcome.policy_ref)
        self.assertIsNone(outcome.policy_reason)

    def test_gateway_upstream_unavailable_is_not_observed_or_filtered(self):
        store = _Store()
        filter_called = []
        boundary = ActionBoundary(
            store,
            ActionScope(("target.test",), ("http",), (80,)),
            SimpleNamespace(filter=lambda *a, **k: filter_called.append(True)),
            lambda action: RawResponse(
                502, "text/plain", b"upstream unavailable",
                response_source="gateway", communication_status="upstream_unavailable",
            ),
        )
        boundary.scope_guard.evaluate = lambda *args: SimpleNamespace(outcome=DecisionOutcome.ALLOW)
        boundary.restraint.decide = lambda *args: SimpleNamespace(outcome=DecisionOutcome.ALLOW)
        with patch("tempera.agent.action_boundary.AssetStore") as assets, \
             patch("tempera.agent.intercept.review_action", return_value=("allow", None)):
            assets.return_value.action_in_scope.return_value = True
            outcome = boundary.execute(1, 1, "w1", HttpAction("GET", "http://target.test/ok", "probe"))
        self.assertEqual(outcome.status, "transport_failed")
        self.assertEqual(outcome.response_source, "gateway")
        self.assertEqual(outcome.communication_status, "upstream_unavailable")
        self.assertEqual(outcome.filter_status, "not_run")
        self.assertFalse(filter_called)

    def test_real_target_5xx_remains_an_observed_filtered_response(self):
        store = _Store()
        boundary = ActionBoundary(
            store,
            ActionScope(("target.test",), ("http",), (80,)),
            SimpleNamespace(filter=lambda body, *a, **k: body),
            lambda action: RawResponse(503, "text/plain", b"real target error"),
        )
        boundary.scope_guard.evaluate = lambda *args: SimpleNamespace(outcome=DecisionOutcome.ALLOW)
        boundary.restraint.decide = lambda *args: SimpleNamespace(outcome=DecisionOutcome.ALLOW)
        with patch("tempera.agent.action_boundary.AssetStore") as assets, \
             patch("tempera.agent.intercept.review_action", return_value=("allow", None)), \
             patch("tempera.agent.traffic.record_filtered_traffic"):
            assets.return_value.action_in_scope.return_value = True
            outcome = boundary.execute(1, 1, "w1", HttpAction("GET", "http://target.test/ok", "probe"))
        self.assertEqual(outcome.status, "filtered")
        self.assertEqual(outcome.status_code, 503)
        self.assertEqual(outcome.response_source, "target")
        self.assertEqual(outcome.communication_status, "response_received")
        self.assertEqual(outcome.filter_status, "filtered")

    def test_gateway_operator_block_is_a_policy_outcome_without_target_observation(self):
        store = _Store()
        boundary = ActionBoundary(
            store,
            ActionScope(("target.test",), ("http",), (80,)),
            SimpleNamespace(filter=lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not filter"))),
            lambda action: RawResponse(
                403, "text/plain", b"blocked",
                response_source="gateway", communication_status="policy_blocked",
            ),
        )
        boundary.scope_guard.evaluate = lambda *args: SimpleNamespace(outcome=DecisionOutcome.ALLOW)
        boundary.restraint.decide = lambda *args: SimpleNamespace(outcome=DecisionOutcome.ALLOW)
        with patch("tempera.agent.action_boundary.AssetStore") as assets, \
             patch("tempera.agent.intercept.review_action", return_value=("allow", None)):
            assets.return_value.action_in_scope.return_value = True
            outcome = boundary.execute(1, 1, "w1", HttpAction("GET", "http://target.test/ok", "probe"))
        self.assertEqual(outcome.status, "denied")
        self.assertEqual(outcome.policy_ref, "gateway_operator")
        self.assertEqual(outcome.communication_status, "policy_blocked")
        self.assertEqual(outcome.filter_status, "not_run")


if __name__ == "__main__":
    unittest.main()
