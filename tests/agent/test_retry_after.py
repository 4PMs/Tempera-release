import unittest
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

from tempera.executor.http_executor import _retry_after_seconds
from tempera.executor.request_budget import RequestBudget


class RetryAfterParsing(unittest.TestCase):
    def test_delta_seconds(self):
        self.assertEqual(_retry_after_seconds({"Retry-After": "7"}), 7.0)

    def test_http_date(self):
        when = datetime.now(timezone.utc) + timedelta(seconds=30)
        value = _retry_after_seconds({"retry-after": format_datetime(when, usegmt=True)})
        self.assertIsNotNone(value)
        self.assertGreater(value, 20)
        self.assertLessEqual(value, 31)

    def test_missing_or_invalid_values(self):
        self.assertIsNone(_retry_after_seconds({}))
        self.assertIsNone(_retry_after_seconds({"Retry-After": "soon"}))
        self.assertIsNone(_retry_after_seconds(None))

    def test_past_date_is_zero(self):
        when = datetime.now(timezone.utc) - timedelta(seconds=30)
        self.assertEqual(
            _retry_after_seconds({"Retry-After": format_datetime(when, usegmt=True)}),
            0.0,
        )


class RetryWait(unittest.TestCase):
    def _budget(self, **kwargs):
        slept = []
        budget = RequestBudget(sleeper=slept.append, **kwargs)
        return budget, slept

    def test_retry_after_wins_over_backoff(self):
        budget, slept = self._budget(
            max_retries=2, retry_backoff_seconds=0.1, max_retry_delay_seconds=5.0
        )
        budget.sleep_before_retry(1, retry_after=2.0)
        self.assertEqual(slept, [2.0])

    def test_retry_after_is_capped(self):
        budget, slept = self._budget(
            max_retries=2, retry_backoff_seconds=0.1, max_retry_delay_seconds=3.0
        )
        budget.sleep_before_retry(1, retry_after=120.0)
        self.assertEqual(slept, [3.0])

    def test_no_wait_without_backoff_or_header(self):
        budget, slept = self._budget(max_retries=2)
        budget.sleep_before_retry(1)
        self.assertEqual(slept, [])


if __name__ == "__main__":
    unittest.main()
