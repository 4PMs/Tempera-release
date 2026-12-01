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


if __name__ == "__main__":
    unittest.main()
