"""Regression for runner._resolved_max_run_seconds: an explicit runtime.max_run_seconds=0 must stay 0
(TaskStore treats a stored timeout_seconds==0 as no deadline; see storage/task_store.py's
`deadline = at + task['timeout_seconds'] if task['timeout_seconds'] else None`), not be silently
coerced into the 900s default by a falsy-value short-circuit."""

from tempera.agent.runner import _resolved_max_run_seconds


def test_explicit_zero_is_preserved_as_no_timeout():
    assert _resolved_max_run_seconds({"max_run_seconds": 0}) == 0


def test_missing_key_falls_back_to_default():
    assert _resolved_max_run_seconds({}) == 900


def test_explicit_null_falls_back_to_default():
    assert _resolved_max_run_seconds({"max_run_seconds": None}) == 900


def test_explicit_positive_value_is_preserved():
    assert _resolved_max_run_seconds({"max_run_seconds": 60}) == 60
