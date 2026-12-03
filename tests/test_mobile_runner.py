from __future__ import annotations

import json

from tempera.mobile import runner
from tempera.mobile.contracts import MobileAssessmentResult


class FakeAdapter:
    def __init__(self, policy, transport, *, inspector):
        self.policy = policy
        self.transport = transport
        self.inspector = inspector

    def inspect_approved_application(self, package_name):
        assert package_name == "owasp.mstg.uncrackable1"
        return MobileAssessmentResult(status="completed", evidence_kinds=("mobile_application_profile",))


def test_mobile_runner_resolves_the_serial_only_from_the_local_registry(tmp_path, monkeypatch):
    device_ref = "android-0123456789abcdef"
    config = tmp_path / "agent-config.json"
    config.write_text(json.dumps({"mobile": {"device_ref": device_ref, "package_name": "owasp.mstg.uncrackable1"}}), encoding="utf-8")
    registry = tmp_path / "enrollments.json"
    registry.write_text(json.dumps({"enrollments": [{
        "device_ref": device_ref,
        "adb_serial": "emulator-only-secret",
        "approved_packages": ["owasp.mstg.uncrackable1"],
    }]}), encoding="utf-8")
    monkeypatch.setenv("TEMPERA_MOBILE_ENROLLMENTS_FILE", str(registry))
    monkeypatch.setattr(runner, "MobileAssessmentAdapter", FakeAdapter)

    result = runner.run_profile(config)

    assert result["status"] == "completed"
    assert result["goal_met"] is True
    assert result["mobile_assessment"]["status"] == "completed"
    assert "emulator-only-secret" not in json.dumps(result)


def test_mobile_runner_refuses_a_package_that_is_not_locally_enrolled(tmp_path, monkeypatch):
    device_ref = "android-0123456789abcdef"
    config = tmp_path / "agent-config.json"
    config.write_text(json.dumps({"mobile": {"device_ref": device_ref, "package_name": "com.example.denied"}}), encoding="utf-8")
    registry = tmp_path / "enrollments.json"
    registry.write_text(json.dumps({"enrollments": [{
        "device_ref": device_ref,
        "adb_serial": "emulator-only-secret",
        "approved_packages": ["owasp.mstg.uncrackable1"],
    }]}), encoding="utf-8")
    monkeypatch.setenv("TEMPERA_MOBILE_ENROLLMENTS_FILE", str(registry))

    try:
        runner.run_profile(config)
    except runner.MobileRunConfigurationError as exc:
        assert "not locally enrolled" in str(exc)
    else:
        raise AssertionError("the unapproved package must be refused")


def test_mobile_runner_interprets_a_korean_backup_request_as_one_safe_check(tmp_path, monkeypatch):
    device_ref = "android-0123456789abcdef"
    config = tmp_path / "agent-config.json"
    config.write_text(json.dumps({
        "mobile": {"device_ref": device_ref, "package_name": "owasp.mstg.uncrackable1"},
        "goal": {"description": "이 앱의 백업 노출만 확인해줘"},
    }), encoding="utf-8")
    registry = tmp_path / "enrollments.json"
    registry.write_text(json.dumps({"enrollments": [{
        "device_ref": device_ref,
        "adb_serial": "emulator-only-secret",
        "approved_packages": ["owasp.mstg.uncrackable1"],
    }]}), encoding="utf-8")
    monkeypatch.setenv("TEMPERA_MOBILE_ENROLLMENTS_FILE", str(registry))
    monkeypatch.setattr(runner, "MobileAssessmentAdapter", FakeAdapter)

    result = runner.run_profile(config)

    assessment = result["mobile_assessment"]
    assert assessment["requested_checks"] == ["backup_config"]
    assert set(assessment["observations"]) == {"backup_config"}
    assert assessment["plan"]["source"] == "deterministic"


def test_mobile_runner_blocks_an_ambiguous_request_before_adb_access(tmp_path, monkeypatch):
    device_ref = "android-0123456789abcdef"
    config = tmp_path / "agent-config.json"
    config.write_text(json.dumps({
        "mobile": {"device_ref": device_ref, "package_name": "owasp.mstg.uncrackable1"},
        "goal": {"description": "앱을 수정해서 보안 상태를 바꿔줘"},
    }), encoding="utf-8")
    registry = tmp_path / "enrollments.json"
    registry.write_text(json.dumps({"enrollments": [{
        "device_ref": device_ref,
        "adb_serial": "emulator-only-secret",
        "approved_packages": ["owasp.mstg.uncrackable1"],
    }]}), encoding="utf-8")
    monkeypatch.setenv("TEMPERA_MOBILE_ENROLLMENTS_FILE", str(registry))
    monkeypatch.setattr(runner, "MobileAssessmentAdapter", FakeAdapter)

    result = runner.run_profile(config)

    assert result["status"] == "blocked"
    assert result["termination_reason"] == "mobile_instruction_needs_clarification"
