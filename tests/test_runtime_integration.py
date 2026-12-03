from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from tempera.agent.run_usage import BudgetedProvider, TokenBudgetExceeded, UsageLog
from tempera.runtime.config import merge_console_run_config


class _Response:
    provider = "test"
    model = "test-model"
    usage = {"prompt_tokens": 5, "completion_tokens": 3, "total_tokens": 8}


class _Provider:
    def __init__(self):
        self.calls: list[int | None] = []

    def generate(self, *, system_prompt: str, user_prompt: str, max_tokens: int | None = None, **kwargs):
        self.calls.append(max_tokens)
        return _Response()


def test_console_public_run_settings_reach_runtime_without_secrets(tmp_path: Path):
    config_path = tmp_path / "agent-config.json"
    config_path.write_text("{}", encoding="utf-8")
    (tmp_path / "config.json").write_text(json.dumps({
        "roe_policy_snapshot": {"compiled_policy": {"impact_policy": {}}},
        "run_token_budget": 500,
        "verification_mode": "shadow",
        "gateway": {"enabled": True, "control_token_env": "TEST_GATEWAY_TOKEN"},
        "provider_api_key": "must-not-cross-runtime-bridge",
    }), encoding="utf-8")

    result = merge_console_run_config(config_path, {"target": {"url": "http://target.test"}})

    assert result["run_token_budget"] == 500
    assert result["verification"]["mode"] == "shadow"
    assert result["gateway"]["enabled"] is True
    assert "provider_api_key" not in result


def test_budgeted_provider_reserves_and_settles_actual_usage():
    provider = _Provider()
    log = UsageLog(budget=160)
    wrapped = BudgetedProvider(provider, log)

    response = wrapped.generate(system_prompt="system", user_prompt="hello", max_tokens=60)

    assert response.usage["total_tokens"] == 8
    assert provider.calls[0] is not None and provider.calls[0] <= 60
    state = log.budget_state()
    assert state["used"] == 8
    assert state["reserved"] == 0


def test_budget_reservation_is_atomic_across_concurrent_calls():
    # The request is 14 characters, a 5 token input estimate: 5 + 10 requested output is 15, so a budget of 20 holds exactly one reservation.
    log = UsageLog(budget=20)

    def reserve():
        reservation = log.reserve_request({"prompt": "x"}, requested_output_tokens=10)
        return reservation

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(reserve) for _ in range(2)]
        results = []
        for future in futures:
            try:
                results.append(future.result())
            except TokenBudgetExceeded:
                results.append(None)

    assert sum(result is not None for result in results) == 1
    with pytest.raises(TokenBudgetExceeded):
        log.reserve_request({"prompt": "x"}, requested_output_tokens=10)
