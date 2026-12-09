"""Every HTTP action-creation path must get the same mandatory-approval floor for a state-changing method.

Regression for an ActionBoundary gap found during the Capability/RoE separation audit: the mandatory-approval
floor in ActionBoundary.execute() checked ``action.method == 'POST'`` by name instead of a method-derived
state-changing signal. In the normal Worker dispatch path this was harmless, because WorkerToolDispatcher
already derives ``may_modify_state`` from the method before building the HttpAction. But other callers build
HttpAction directly (worker_dispatch.WorkerToolDispatcher._safe_proof's alternative candidates, in particular)
and may leave ``may_modify_state`` at its default of False. PUT/PATCH/DELETE never got the floor that POST got,
so a caller-supplied ``may_modify_state=False`` could silently drop the approval requirement for those methods.
These tests confirm the floor now applies uniformly to POST/PUT/PATCH/DELETE regardless of the caller-supplied
``may_modify_state`` flag, while GET/HEAD/OPTIONS remain unaffected and all seven standard methods stay
supported (no method is turned into a capability refusal).
"""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tempera.agent.action_boundary import ActionBoundary, ActionScope, HttpAction
from tempera.decision.models import DecisionOutcome, DecisionRecord, DecisionStage


class _Store:
    def worker_still_active(self, *args, **kwargs):
        return True

    def reserve_action(self, *args, **kwargs):
        return True

    def has_action_attempt(self, *args, **kwargs):
        return False

    def show(self, *args, **kwargs):
        return {"deadline_at": None}

    def action_still_active(self, *args, **kwargs):
        return True

    def finish_action(self, *args, **kwargs):
        return True


def _allowing_boundary():
    boundary = ActionBoundary(
        _Store(), ActionScope(("target.test",), ("http",), (80,)),
        SimpleNamespace(filter=lambda *a, **k: (b"ok", False)),
        lambda action: SimpleNamespace(status_code=200, content_type="text/plain", body=b"ok", headers=()),
    )
    boundary.scope_guard.evaluate = lambda *args: DecisionRecord(
        stage=DecisionStage.SCOPE, outcome=DecisionOutcome.ALLOW, actor="scope_guard", reason="in scope",
    )
    boundary.restraint.decide = lambda *args: DecisionRecord(
        stage=DecisionStage.RESTRAINT, outcome=DecisionOutcome.ALLOW, actor="restraint", reason="first attempt",
    )
    return boundary


def _patched_asset_store():
    return patch("tempera.agent.action_boundary.AssetStore",
                 return_value=SimpleNamespace(action_in_scope=lambda *a, **k: True))


class StateChangingApprovalFloorTests(unittest.TestCase):
    def test_every_state_changing_method_requires_approval_even_when_may_modify_state_is_false(self):
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            with self.subTest(method=method):
                boundary = _allowing_boundary()
                action = HttpAction(method, "http://target.test/resource", "probe", may_modify_state=False)
                with _patched_asset_store(), patch("tempera.agent.intercept.review_action") as review:
                    review.return_value = ("ask", 1)
                    outcome = boundary.execute(1, 1, "w1", action)
                self.assertTrue(review.call_args.kwargs["require_approval"],
                                 f"{method} must still require approval when may_modify_state=False")
                self.assertEqual(outcome.status, "approval_required")

    def test_read_only_methods_do_not_force_approval_by_method_alone(self):
        for method in ("GET", "HEAD", "OPTIONS"):
            with self.subTest(method=method):
                boundary = _allowing_boundary()
                action = HttpAction(method, "http://target.test/resource", "probe", may_modify_state=False)
                with _patched_asset_store(), patch("tempera.agent.intercept.review_action") as review:
                    review.return_value = ("allow", None)
                    boundary.execute(1, 1, "w1", action)
                self.assertFalse(review.call_args.kwargs["require_approval"])

    def test_a_caller_supplied_may_modify_state_true_still_forces_approval_for_read_methods(self):
        # The floor is additive: a caller that correctly flags a read method as state-changing (an unusual
        # GET-with-side-effects case) is still honored; the fix never narrows the existing contract.
        boundary = _allowing_boundary()
        action = HttpAction("GET", "http://target.test/resource", "probe", may_modify_state=True)
        with _patched_asset_store(), patch("tempera.agent.intercept.review_action") as review:
            review.return_value = ("ask", 1)
            boundary.execute(1, 1, "w1", action)
        self.assertTrue(review.call_args.kwargs["require_approval"])

    def test_safe_proof_alternative_candidates_get_the_same_floor_as_the_normal_execution_path(self):
        # worker_dispatch._safe_proof builds HttpAction candidates directly, leaving may_modify_state at its
        # default of False; execute() must still apply the state-changing floor when such a candidate runs.
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            with self.subTest(method=method):
                boundary = _allowing_boundary()
                candidate = HttpAction(method, "http://target.test/alt-resource", "approved alternative proof")
                self.assertFalse(candidate.may_modify_state)
                with _patched_asset_store(), patch("tempera.agent.intercept.review_action") as review:
                    review.return_value = ("ask", 2)
                    outcome = boundary.execute(1, 1, "w1-safe-proof", candidate)
                self.assertTrue(review.call_args.kwargs["require_approval"])
                self.assertEqual(outcome.status, "approval_required")


if __name__ == "__main__":
    unittest.main()
