from types import SimpleNamespace

from tests.benchmark.run_console_eval import request_body


def _args(**overrides):
    values = {
        "model": "deepseek-chat",
        "workers": 2,
        "approval_mode": "auto",
        "goal": None,
        "token_budget": 300000,
        "max_steps": 60,
        "timeout": 300,
        "intent_semantic": False,
        "no_semantic": False,
        "no_objectives": False,
        "scope_include": ["/app/"],
        "roe_id": None,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_coverage_runner_preserves_product_intent_judge_default():
    body = request_body(_args(), "http://127.0.0.1:1234")
    assert body["run_profile"] == "benchmark"
    assert "verification_intent_semantic" not in body
    assert request_body(_args(intent_semantic=True), "http://127.0.0.1:1234")["verification_intent_semantic"] is True
