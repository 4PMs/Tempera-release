"""Peak / off-peak pricing from an operator-supplied schedule. The numbers are the published deepseek-flash rates the operator copied
into the config (see docs); the code itself carries no price table."""
import unittest

from tempera.agent.run_usage import pricing_from_config, summarize

# Copied by the operator from the provider's pricing page (USD per 1M tokens, schedule in UTC).
CONFIG = {"pricing": {"deepseek-flash": {
    "peak": {"input_per_million": 0.3, "output_per_million": 1.2, "cache_read_per_million": 0.006},
    "off_peak": {"input_per_million": 0.15, "output_per_million": 0.6, "cache_read_per_million": 0.003},
    "peak_hours_utc": [[1, 4], [6, 10]],
    "peak_weekdays_only": True}}}


def call(at, *, prompt=1_000_000, completion=1_000_000, cached=0, model="deepseek-flash", **extra):
    return {"agent": "planner", "ok": True, "model": model, "provider": "deepseek", "attempt": 0, "at": at,
            "prompt_tokens": prompt, "completion_tokens": completion, "total_tokens": prompt + completion,
            "cache_read_tokens": cached, "cache_creation_tokens": None, **extra}


TUESDAY = "2026-12-01"   # a weekday
SUNDAY = "2026-12-06"


def cost(*calls):
    return summarize(list(calls), pricing=pricing_from_config(CONFIG))


class Schedule(unittest.TestCase):
    def test_the_config_is_parsed_into_a_schedule(self):
        rates = pricing_from_config(CONFIG)["deepseek-flash"]["schedule"]
        self.assertEqual(rates["peak_hours_utc"], ((1, 4), (6, 10)))
        self.assertTrue(rates["weekdays_only"])

    def test_off_peak_and_peak_weekday_rates_apply_by_the_hour_the_call_was_made(self):
        off = cost(call(f"{TUESDAY}T10:07:29+00:00"))   # the real run's hour: peak ended at 10:00
        peak = cost(call(f"{TUESDAY}T06:00:00+00:00"))
        self.assertEqual(off["cost_usd"], 0.75)    # 0.15 + 0.6
        self.assertEqual(peak["cost_usd"], 1.5)    # 0.3 + 1.2
        self.assertEqual(off["cost_basis"], "operator_rate_schedule")

    def test_window_edges_are_start_inclusive_end_exclusive(self):
        self.assertEqual(cost(call(f"{TUESDAY}T01:00:00+00:00"))["cost_usd"], 1.5)
        self.assertEqual(cost(call(f"{TUESDAY}T03:59:59+00:00"))["cost_usd"], 1.5)
        self.assertEqual(cost(call(f"{TUESDAY}T04:00:00+00:00"))["cost_usd"], 0.75)
        self.assertEqual(cost(call(f"{TUESDAY}T09:59:59+00:00"))["cost_usd"], 1.5)
        self.assertEqual(cost(call(f"{TUESDAY}T10:00:00+00:00"))["cost_usd"], 0.75)

    def test_weekends_are_off_peak_even_in_a_peak_hour(self):
        self.assertEqual(cost(call(f"{SUNDAY}T07:00:00+00:00"))["cost_usd"], 0.75)

    def test_other_time_zones_are_converted_to_utc(self):
        self.assertEqual(cost(call(f"{TUESDAY}T15:00:00+09:00"))["cost_usd"], 1.5)  # 06:00 UTC

    def test_cache_hits_are_charged_once_at_the_cache_rate_not_also_as_input(self):
        # 400k of the 1M prompt tokens were cache hits: (600k * 0.15 + 400k * 0.003 + 1M * 0.6) / 1M
        result = cost(call(f"{TUESDAY}T10:30:00+00:00", cached=400_000))
        self.assertEqual(result["cost_usd"], round((600_000 * 0.15 + 400_000 * 0.003 + 1_000_000 * 0.6) / 1_000_000, 6))

    def test_a_call_with_no_usable_time_is_unpriced_not_guessed(self):
        for at in (None, "", "yesterday"):
            with self.subTest(at):
                result = cost(call(at))
                self.assertIsNone(result["cost_usd"])
                self.assertFalse(result["cost_complete"])

    def test_a_model_without_a_schedule_is_unpriced(self):
        result = cost(call(f"{TUESDAY}T10:30:00+00:00", model="deepseek-chat"))
        self.assertIsNone(result["cost_usd"])

    def test_the_holiday_limit_is_stated_with_the_cost(self):
        self.assertEqual(cost(call(f"{TUESDAY}T10:30:00+00:00"))["cost_notes"], ["public_holidays_not_applied"])

    def test_malformed_schedules_are_ignored(self):
        bad = {"pricing": {"m": {"peak": {"input_per_million": 1, "output_per_million": 1},
                                 "off_peak": {"input_per_million": 1, "output_per_million": 1},
                                 "peak_hours_utc": [[5, 3]]}}}
        self.assertEqual(pricing_from_config(bad), {})
        missing = {"pricing": {"m": {"peak": {"input_per_million": 1, "output_per_million": 1}, "peak_hours_utc": [[1, 2]]}}}
        self.assertEqual(pricing_from_config(missing), {})

    def test_flat_rates_still_work_without_a_timestamp(self):
        flat = {"pricing": {"m1": {"input_per_million": 1.0, "output_per_million": 2.0}}}
        result = summarize([call(None, model="m1", prompt=1000, completion=500)], pricing=pricing_from_config(flat))
        self.assertEqual((result["cost_usd"], result["cost_basis"], result["cost_notes"]), (0.002, "operator_rates", []))


if __name__ == "__main__":
    unittest.main()
