"""How a model call's input is estimated before it is made, against the provider's own count.

Measured on a CVE-Bench Run (DeepSeek, 12,000 token budget): a 10,256 character request cost 2,916 input tokens. Reserving one token per
character set aside 10,256 for it, and the next request (11,813 characters, about 3,350 tokens) was refused with 8,650 tokens still available."""
import json

import pytest

from tempera.agent.run_usage import TokenBudgetExceeded, UsageLog


def request(chars):
    return {"args": [], "kwargs": {"prompt": "a" * chars}}


def encoded_chars(value):
    return len(json.dumps(value, ensure_ascii=False, default=str, separators=(",", ":")))


def test_the_measured_run_is_no_longer_refused_with_most_of_its_budget_unspent():
    log = UsageLog(budget=12000)
    first = log.reserve_request(request(10_240), requested_output_tokens=10000)
    log.settle_request(first, {"prompt_tokens": 2916, "completion_tokens": 434, "total_tokens": 3350})
    state = log.budget_state()
    assert (state["used"], state["reserved"], state["remaining"]) == (3350, 0, 8650)
    second = log.reserve_request(request(11_790), requested_output_tokens=10000)         # refused before: 11,813 characters > 8,650
    assert second.max_output_tokens and second.max_output_tokens >= 1
    assert log.budget_state()["reserved"] == second.estimate


def test_an_ascii_request_is_estimated_below_one_token_per_character_and_never_above_it():
    log = UsageLog(budget=100000)
    value = request(9000)
    reservation = log.reserve_request(value, requested_output_tokens=100)
    input_estimate = reservation.estimate - reservation.max_output_tokens
    assert input_estimate < encoded_chars(value)
    assert input_estimate >= encoded_chars(value) // 4        # still above what such text really costs (about 3.5 characters a token)


def test_every_character_outside_ascii_is_still_at_least_one_token():
    log = UsageLog(budget=100000)
    text = "한국어 점검 목표 " * 300
    value = {"args": [], "kwargs": {"prompt": text}}
    reservation = log.reserve_request(value, requested_output_tokens=100)
    input_estimate = reservation.estimate - reservation.max_output_tokens
    non_ascii = sum(1 for ch in text if ord(ch) > 127)
    assert input_estimate >= non_ascii                     # not cheaper than before for these characters
    assert input_estimate <= encoded_chars(value)          # and never above the old one-token-per-character estimate


def test_a_request_made_only_of_non_ascii_text_is_estimated_exactly_as_before():
    log = UsageLog(budget=100000)
    value = "가" * 2000                                    # a bare string: the only ASCII characters are the two quotes
    reservation = log.reserve_request(value, requested_output_tokens=100)
    input_estimate = reservation.estimate - reservation.max_output_tokens
    assert abs(input_estimate - encoded_chars(value)) <= 1


def test_a_request_the_provider_counts_denser_lowers_the_ratio_for_the_calls_after_it():
    log = UsageLog(budget=1_000_000)
    first = log.reserve_request(request(3000), requested_output_tokens=10)
    first_input = first.estimate - first.max_output_tokens
    log.settle_request(first, {"prompt_tokens": 2000, "completion_tokens": 5, "total_tokens": 2005})      # 1.5 characters a token
    second = log.reserve_request(request(3000), requested_output_tokens=10)
    assert second.estimate - second.max_output_tokens > first_input
    # a looser request afterwards does not raise it again
    third = log.reserve_request(request(3000), requested_output_tokens=10)
    log.settle_request(third, {"prompt_tokens": 100, "completion_tokens": 5, "total_tokens": 105})
    fourth = log.reserve_request(request(3000), requested_output_tokens=10)
    assert fourth.estimate - fourth.max_output_tokens == second.estimate - second.max_output_tokens


def test_reservations_still_cannot_exceed_the_budget_and_a_spent_budget_refuses():
    log = UsageLog(budget=1000)
    reserved = []
    with pytest.raises(TokenBudgetExceeded):
        while True:
            reserved.append(log.reserve_request(request(600), requested_output_tokens=400))
    assert sum(item.estimate for item in reserved) <= 1000
    assert log.budget_state()["reserved"] == sum(item.estimate for item in reserved)
    for item in reserved:
        log.settle_request(item, {"prompt_tokens": 150, "completion_tokens": 100, "total_tokens": 250})
    spent = UsageLog(budget=300)
    spent.settle_request(spent.reserve_request(request(10), requested_output_tokens=50), {"total_tokens": 300})
    assert spent.budget_state()["exhausted"] is True
    with pytest.raises(TokenBudgetExceeded):
        spent.reserve_request(request(10), requested_output_tokens=50)


def test_a_call_without_a_reported_count_is_charged_its_estimate_and_says_so():
    log = UsageLog(budget=10000)
    reservation = log.reserve_request(request(300), requested_output_tokens=50)
    log.settle_request(reservation, None)
    state = log.budget_state()
    assert state["used"] == reservation.estimate and state["estimated_used"] == reservation.estimate
