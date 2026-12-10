import pytest
from tempera.runtime.config import inventory_target, resolve_runtime_configuration

from tests.console.test_console_coverage_config import console_config


def test_omitted_timeout_uses_default_and_explicit_120_is_not_a_sentinel():
    assert resolve_runtime_configuration({"runtime": {}}).max_run_seconds == 0
    assert resolve_runtime_configuration({"runtime": {"max_run_seconds": 120}}).max_run_seconds == 120


def test_explicit_zero_timeout_remains_no_deadline_for_task_store_compatibility():
    assert resolve_runtime_configuration({"runtime": {"max_run_seconds": 0}}).max_run_seconds == 0


def test_effective_runtime_is_typed_and_rejects_invalid_operational_values():
    settings = resolve_runtime_configuration({"runtime": {"worker_count": 3, "request_timeout_seconds": 2}})
    assert settings.worker_count == 3
    assert settings.request_timeout_seconds == 2

    try:
        resolve_runtime_configuration({"runtime": {"request_timeout_seconds": 0}})
    except ValueError as exc:
        assert "request_timeout_seconds" in str(exc)
    else:
        raise AssertionError("non-positive request timeout must be rejected")

    try:
        resolve_runtime_configuration({"runtime": {"request_timeout_seconds": 2.5}})
    except ValueError as exc:
        assert "request_timeout_seconds" in str(exc)
    else:
        raise AssertionError("fractional request timeout must be rejected")


def test_a_vm_target_without_an_identifier_is_a_configuration_error():
    with pytest.raises(ValueError, match="target.identifier"):
        inventory_target({"target": {"kind": "vm", "identifier": ""}})


def test_console_records_the_same_effective_runtime_configuration_consumed_by_runtime():
    config = console_config(timeout=120)
    assert config["runtime"]["max_run_seconds"] == 120
    assert config["effective_configuration"]["runtime"]["max_run_seconds"] == 120
    assert config["effective_configuration"]["runtime"]["request_timeout_seconds"] == 10
