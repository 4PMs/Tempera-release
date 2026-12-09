from __future__ import annotations

import json
from types import SimpleNamespace

from tempera.mobile import runner
from tempera.mobile.contracts import (
    MobileApplicationProfile,
    MobileAssessmentResult,
    MobileDeviceRef,
    MobileFinding,
    MobileStaticSignal,
    MobileRuntimeObservation,
)
from tempera.mobile.verification import MobileVerificationEngine, MobileVerificationEvidence
from tempera.mobile.gateway import read_mobile_safe_proof
from hashlib import sha256
from console.backend.runs.mobile_safe_proof_request import request_configured_safe_proof
from console.contracts.models import MobileRunSpec


class FakeAdapter:
    def __init__(self, policy, transport, *, inspector):
        self.policy = policy
        self.transport = transport
        self.inspector = inspector

    def inspect_approved_application(self, package_name):
        assert package_name == "owasp.mstg.uncrackable1"
        return MobileAssessmentResult(status="completed", evidence_kinds=("mobile_application_profile",))

    def observe_approved_application_runtime(self, package_name):
        return MobileRuntimeObservation(package_name, False, None, "not_approved")


def test_console_contract_allows_the_only_gateway_safe_proof_candidate():
    selected = MobileRunSpec(
        device_ref="android-0123456789abcdef",
        package_name="owasp.mstg.uncrackable1",
        verification_candidate_id="mobile-client-side-secret-guard-review",
    )
    assert selected.verification_candidate_id == "mobile-client-side-secret-guard-review"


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


def test_mobile_runner_recheck_confirms_only_the_configuration_not_a_vulnerability(tmp_path, monkeypatch):
    device_ref = "android-0123456789abcdef"
    config = tmp_path / "agent-config.json"
    config.write_text(json.dumps({
        "mobile": {
            "device_ref": device_ref,
            "package_name": "owasp.mstg.uncrackable1",
            "verification_candidate_id": "mobile-allow-backup-review",
        },
        "environment_id": "mobile-lab",
    }), encoding="utf-8")
    registry = tmp_path / "enrollments.json"
    registry.write_text(json.dumps({"enrollments": [{
        "device_ref": device_ref,
        "adb_serial": "emulator-only-secret",
        "approved_packages": ["owasp.mstg.uncrackable1"],
    }]}), encoding="utf-8")

    class RecheckAdapter(FakeAdapter):
        def inspect_approved_application(self, package_name):
            return MobileAssessmentResult(
                status="completed",
                application=MobileApplicationProfile(
                    device=MobileDeviceRef(device_ref), package_name=package_name,
                    version_name="1.0", min_sdk=19, target_sdk=28,
                    allow_backup=True, debuggable=False, exported_components=(),
                    requested_permissions=(), apk_sha256="a" * 64,
                ),
                findings=(MobileFinding(
                    id="mobile-allow-backup-review", title="Application permits Android backup",
                    status="review_required", rationale="android:allowBackup is enabled.",
                ),),
                evidence_kinds=("mobile_application_profile",),
            )

    monkeypatch.setenv("TEMPERA_MOBILE_ENROLLMENTS_FILE", str(registry))
    monkeypatch.setattr(runner, "MobileAssessmentAdapter", RecheckAdapter)

    result = runner.run_profile(config)

    verification = result["mobile_assessment"]["verification"]
    assert verification["status"] == "configuration_confirmed"
    assert verification["vulnerability_verdict"] == "inconclusive"
    assert verification["risk_hypothesis"]["status"] == "review_required"
    assert "백업" in verification["risk_hypothesis"]["title"]
    assert "수행하지 않았습니다" in verification["risk_hypothesis"]["safe_proof"]
    assert "emulator-only-secret" not in json.dumps(result)


def test_mobile_verification_requires_independent_safe_proof_for_static_candidate():
    application = MobileApplicationProfile(
        device=MobileDeviceRef("android-0123456789abcdef"), package_name="com.example.app",
        version_name="1", min_sdk=28, target_sdk=35, allow_backup=False,
        debuggable=False, exported_components=(), requested_permissions=(), apk_sha256="a" * 64,
    )
    signals = (
        MobileStaticSignal("root", "root_tamper_detection", "root indicator", 1),
        MobileStaticSignal("secret", "secret_handling", "secret indicator", 1),
    )
    engine = MobileVerificationEngine()
    pending = engine.evaluate("mobile-client-side-secret-guard-review", application, signals)
    assert pending.status == "inconclusive"
    assert "independent Gateway Safe Proof" in pending.missing_evidence

    verified = engine.evaluate(
        "mobile-client-side-secret-guard-review", application, signals,
        MobileVerificationEvidence(
            candidate_id="mobile-client-side-secret-guard-review", apk_sha256="a" * 64,
            source="independent_gateway", safe_proof_approved=True,
            observation="control_bypass_observed", integrity_verified=True,
            proof_method_id="lab_runtime_probe", proof_sha256="b" * 64,
        ),
    )
    assert verified.status == "verified"
    assert verified.vulnerability_verdict == "verified"


def test_gateway_safe_proof_reader_requires_a_sealed_bound_independent_event(tmp_path):
    export = tmp_path / "gateway-export"
    export.mkdir()
    row = {
        "run_id": "run-1", "kind": "mobile_safe_proof", "attributes": {
            "candidate_id": "mobile-client-side-secret-guard-review", "apk_sha256": "a" * 64,
            "observation": "control_bypass_observed", "safe_proof_approved": True,
            "proof_method_id": "lab_runtime_probe", "proof_sha256": "b" * 64,
        },
    }
    body = (json.dumps(row) + "\n").encode()
    (export / "events.jsonl").write_bytes(body)
    (export / "manifest.json").write_text(json.dumps({
        "run_id": "run-1", "independent": True,
        "files": [{"path": "events.jsonl", "sha256": sha256(body).hexdigest()}],
    }), encoding="utf-8")

    evidence = read_mobile_safe_proof(
        export, run_id="run-1", candidate_id="mobile-client-side-secret-guard-review", apk_sha256="a" * 64,
    )
    assert evidence is not None
    assert evidence.integrity_verified is True
    assert read_mobile_safe_proof(
        export, run_id="run-1", candidate_id="mobile-client-side-secret-guard-review", apk_sha256="b" * 64,
    ) is None


def test_mobile_safe_proof_request_runs_static_and_runtime_checks_without_self_verifying(tmp_path, monkeypatch):
    device_ref = "android-0123456789abcdef"
    config = tmp_path / "agent-config.json"
    config.write_text(json.dumps({"mobile": {
        "device_ref": device_ref,
        "package_name": "owasp.mstg.uncrackable1",
        "verification_candidate_id": "mobile-client-side-secret-guard-review",
    }}), encoding="utf-8")
    registry = tmp_path / "enrollments.json"
    registry.write_text(json.dumps({"enrollments": [{
        "device_ref": device_ref,
        "adb_serial": "emulator-only-secret",
        "approved_packages": ["owasp.mstg.uncrackable1"],
        "allow_runtime_observation": True,
    }]}), encoding="utf-8")

    class SafeProofAdapter(FakeAdapter):
        def inspect_approved_application(self, package_name):
            return MobileAssessmentResult(
                status="completed",
                application=MobileApplicationProfile(
                    device=MobileDeviceRef(device_ref), package_name=package_name,
                    version_name="1.0", min_sdk=19, target_sdk=28,
                    allow_backup=True, debuggable=False, exported_components=(),
                    requested_permissions=(), apk_sha256="a" * 64,
                ),
                findings=(MobileFinding(
                    id="mobile-client-side-secret-guard-review",
                    title="Client-side protection review",
                    status="review_required", rationale="root/tamper and secret signals coexist.",
                ),),
                static_signals=(
                    MobileStaticSignal("root", "root_tamper_detection", "root indicator", 1),
                    MobileStaticSignal("secret", "secret_handling", "secret indicator", 1),
                ),
                evidence_kinds=("mobile_application_profile",),
            )

        def observe_approved_application_runtime(self, package_name):
            return MobileRuntimeObservation(package_name, True, True, "observed")

    monkeypatch.setenv("TEMPERA_MOBILE_ENROLLMENTS_FILE", str(registry))
    monkeypatch.setattr(runner, "MobileAssessmentAdapter", SafeProofAdapter)

    result = runner.run_profile(config)

    assessment = result["mobile_assessment"]
    assert assessment["requested_checks"] == ["static_code", "runtime_state"]
    assert assessment["verification"]["status"] == "inconclusive"
    assert assessment["safe_proof_request"]["status"] == "awaiting_gateway"


def test_safe_proof_command_is_deployment_configured_and_never_reads_command_output(tmp_path, monkeypatch):
    root = tmp_path / "run"
    root.mkdir()
    result = {"mobile_assessment": {
        "application": {"apk_sha256": "a" * 64},
        "review_candidates": [{"id": "mobile-client-side-secret-guard-review"}],
    }}
    config = {"mobile": {"verification_candidate_id": "mobile-client-side-secret-guard-review"}}
    monkeypatch.setenv("TEMPERA_MOBILE_SAFE_PROOF_COMMAND", json.dumps(["gateway-collector"]))

    def fake_run(command, **kwargs):
        assert command[:1] == ["gateway-collector"]
        assert kwargs["stdout"] is not None and kwargs["stderr"] is not None
        export = root / "gateway-export"
        export.mkdir()
        (export / "manifest.json").write_text(
            '{"run_id":"run-1","independent":true}', encoding="utf-8"
        )
        (export / "events.jsonl").write_text("", encoding="utf-8")
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr("console.backend.runs.mobile_safe_proof_request.subprocess.run", fake_run)
    state = request_configured_safe_proof(root, "run-1", config, result)
    assert state == {"status": "sealed"}


def test_safe_proof_command_exposes_only_a_whitelisted_failure_code(tmp_path, monkeypatch):
    root = tmp_path / "run"
    root.mkdir()
    result = {"mobile_assessment": {
        "application": {"apk_sha256": "a" * 64},
        "review_candidates": [{"id": "mobile-client-side-secret-guard-review"}],
    }}
    config = {"mobile": {"verification_candidate_id": "mobile-client-side-secret-guard-review"}}
    monkeypatch.setenv("TEMPERA_MOBILE_SAFE_PROOF_COMMAND", json.dumps(["gateway-collector"]))

    def fake_run(_command, **_kwargs):
        export = root / "gateway-export"
        export.mkdir()
        (export / "safe-proof-status.json").write_text(
            '{"status":"failed","reason":"runtime_unavailable"}', encoding="utf-8"
        )
        return SimpleNamespace(returncode=1)

    monkeypatch.setattr("console.backend.runs.mobile_safe_proof_request.subprocess.run", fake_run)
    state = request_configured_safe_proof(root, "run-1", config, result)
    assert state == {"status": "failed", "reason": "collector_runtime_unavailable"}


def test_safe_proof_command_classifies_native_collector_crash_without_dump(tmp_path, monkeypatch):
    root = tmp_path / "run"
    root.mkdir()
    result = {"mobile_assessment": {
        "application": {"apk_sha256": "a" * 64},
        "review_candidates": [{"id": "mobile-client-side-secret-guard-review"}],
    }}
    config = {"mobile": {"verification_candidate_id": "mobile-client-side-secret-guard-review"}}
    monkeypatch.setenv("TEMPERA_MOBILE_SAFE_PROOF_COMMAND", json.dumps(["gateway-collector"]))
    monkeypatch.setattr(
        "console.backend.runs.mobile_safe_proof_request.subprocess.run",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=139),
    )

    state = request_configured_safe_proof(root, "run-1", config, result)

    assert state == {"status": "failed", "reason": "collector_runtime_crashed"}


def test_safe_proof_bridge_accepts_only_a_bound_independent_export(tmp_path, monkeypatch):
    root = tmp_path / "run"
    root.mkdir()
    bridge = tmp_path / "bridge"
    export = bridge / "exports" / "run-1"
    export.mkdir(parents=True)
    (export / "manifest.json").write_text(
        '{"run_id":"run-1","independent":true}', encoding="utf-8"
    )
    (export / "events.jsonl").write_text("", encoding="utf-8")
    result = {"mobile_assessment": {
        "application": {"apk_sha256": "a" * 64},
        "review_candidates": [{"id": "mobile-client-side-secret-guard-review"}],
    }}
    config = {"mobile": {"verification_candidate_id": "mobile-client-side-secret-guard-review"}}
    monkeypatch.setenv("TEMPERA_MOBILE_SAFE_PROOF_BRIDGE_DIR", str(bridge))

    state = request_configured_safe_proof(root, "run-1", config, result)

    assert state == {"status": "sealed"}
    assert (root / "gateway-export" / "manifest.json").is_file()
    request = json.loads((bridge / "requests" / "run-1.json").read_text(encoding="utf-8"))
    assert request == {
        "apk_sha256": "a" * 64,
        "candidate_id": "mobile-client-side-secret-guard-review",
        "run_id": "run-1",
    }
