"""Local-only Runner for one approved Android application profile.

The Console writes only an opaque device reference and package name into a Run
contract. This module resolves the private ADB serial from a host-local
enrollment registry at execution time, so it never reaches the Console, the
Run contract, or the result artifacts.
"""
from __future__ import annotations

import argparse
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .adapter import MobileAssessmentAdapter
from .adb import AdbTransport
from .apk import ApkInspector
from .contracts import MobileAssessmentPolicy, MobileAssessmentResult
from .instructions import MobileInstructionPlan, plan_mobile_instruction, validate_proposed_checks
from .verification import MobileVerificationEngine
from .playwright_capture import PlaywrightAndroidCapture


class MobileRunConfigurationError(ValueError):
    """The local mobile Run contract or enrollment registry is unusable."""


_RECHECKS: dict[str, tuple[str, str]] = {
    "mobile-allow-backup-review": ("backup_config", "android:allowBackup remains enabled in the inspected packaged manifest."),
    "mobile-debuggable-review": ("debuggable", "android:debuggable remains enabled in the inspected packaged manifest."),
    "mobile-exported-component-review": ("exported_components", "At least one explicitly exported component remains in the inspected packaged manifest."),
    "mobile-target-sdk-review": ("target_sdk", "The inspected package still targets an Android API level below 31."),
}
_SAFE_PROOF_CANDIDATE = "mobile-client-side-secret-guard-review"

# These are deliberately hypotheses, not exploit claims.  The mobile MVP may
# read the enrolled app's manifest but must not extract app data, start a
# backup, invoke components, or alter the emulator just to elevate a finding.
_RISK_HYPOTHESES: dict[str, dict[str, str]] = {
    "mobile-allow-backup-review": {
        "title": "백업 대상 데이터 노출 가능성",
        "hypothesis": "앱이 민감 데이터를 저장하고 Android 백업 경로가 해당 데이터를 포함한다면, 백업 권한을 가진 환경에서 데이터가 노출될 가능성이 있습니다.",
        "potential_impact": "민감 데이터의 의도하지 않은 백업·복구 경로 노출 가능성",
        "safe_proof": "매니페스트의 allowBackup 설정만 재확인했습니다. 앱 데이터 읽기·백업 생성·복구는 수행하지 않았습니다.",
        "required_evidence": "고객 승인 범위 안에서의 데이터 분류, Android 백업 제외 규칙, 독립 Gateway 또는 검증 에이전트 증적",
    },
    "mobile-debuggable-review": {
        "title": "운영 환경 디버그 노출 가능성",
        "hypothesis": "운영 배포본에 디버그 가능 설정이 남아 있고 디버그 인터페이스가 외부에 노출된다면, 진단 정보나 내부 동작이 노출될 가능성이 있습니다.",
        "potential_impact": "디버그 인터페이스·진단 정보의 의도하지 않은 노출 가능성",
        "safe_proof": "매니페스트의 debuggable 설정만 재확인했습니다. 디버거 연결이나 앱 내부 데이터 접근은 수행하지 않았습니다.",
        "required_evidence": "운영 빌드 여부, 디버그 인터페이스 도달 가능성, 승인된 독립 검증 증적",
    },
    "mobile-exported-component-review": {
        "title": "외부 앱 호출 경계 노출 가능성",
        "hypothesis": "명시적으로 export된 컴포넌트가 접근 제어 없이 외부 Intent를 받는다면, 권한 우회나 의도하지 않은 기능 호출로 이어질 가능성이 있습니다.",
        "potential_impact": "권한 검증 누락 시 외부 앱의 기능 호출 또는 데이터 경계 우회 가능성",
        "safe_proof": "exported 컴포넌트 목록만 재확인했습니다. Intent 호출·컴포넌트 실행은 수행하지 않았습니다.",
        "required_evidence": "컴포넌트별 permission·Intent filter·접근 제어 구현의 독립 검증 증적",
    },
    "mobile-target-sdk-review": {
        "title": "레거시 플랫폼 보호 호환성 위험",
        "hypothesis": "낮은 target SDK가 최신 Android 보호 동작을 충분히 적용하지 못하는 경로와 결합된다면, 플랫폼 보호의 공백이 생길 가능성이 있습니다.",
        "potential_impact": "최신 플랫폼 보호 정책 미적용에 따른 호환성·보호 공백 가능성",
        "safe_proof": "target SDK 값만 재확인했습니다. 보호 우회나 권한 요청 시도는 수행하지 않았습니다.",
        "required_evidence": "대상 Android 버전, 실제 권한·저장소·컴포넌트 동작 및 독립 검증 증적",
    },
}


def run_profile(config_path: str | Path) -> dict[str, Any]:
    """Run the one approved package profile named in an agent config."""
    config = _read_json(Path(config_path), "mobile Run configuration")
    mobile = config.get("mobile")
    if not isinstance(mobile, dict):
        raise MobileRunConfigurationError("mobile Run configuration is missing")
    device_ref = mobile.get("device_ref")
    package_name = mobile.get("package_name")
    candidate_id = mobile.get("verification_candidate_id")
    if not isinstance(device_ref, str) or not device_ref.startswith("android-"):
        raise MobileRunConfigurationError("mobile device reference is invalid")
    if not isinstance(package_name, str) or not package_name:
        raise MobileRunConfigurationError("mobile package name is invalid")
    if candidate_id is not None and candidate_id not in {*_RECHECKS, _SAFE_PROOF_CANDIDATE}:
        raise MobileRunConfigurationError("mobile verification candidate is not supported")

    try:
        # A candidate recheck is not natural-language planning: its check is
        # already fixed by the candidate ID accepted above. This avoids both a
        # needless model/keyword decision and any chance of widening scope.
        plan = (
            validate_proposed_checks(
                ("static_code", "runtime_state")
                if candidate_id == _SAFE_PROOF_CANDIDATE
                else [_RECHECKS[candidate_id][0]]
            )
            if candidate_id is not None
            else validate_proposed_checks(mobile["check_ids"])
            if "check_ids" in mobile
            else plan_mobile_instruction(_instruction(config))
        )
    except (TypeError, ValueError) as exc:
        raise MobileRunConfigurationError("mobile check proposal is invalid") from exc
    if plan.clarification_required:
        return _clarification_result(device_ref, package_name, plan)

    enrollment = _resolve_enrollment(device_ref, package_name)
    server_host = os.environ.get("TEMPERA_ADB_SERVER_HOST")
    server_port = os.environ.get("TEMPERA_ADB_SERVER_PORT")
    try:
        adb = AdbTransport(
            os.environ.get("TEMPERA_ADB_EXECUTABLE", "adb"),
            server_host=server_host or None,
            server_port=int(server_port) if server_port else None,
        )
    except ValueError as exc:
        raise MobileRunConfigurationError("ADB server configuration is invalid") from exc
    # Capture is presentation-only and is never attempted for a physical
    # device, even if an enrollment was incorrectly configured with the flag.
    allow_capture = (
        enrollment.get("allow_emulator_capture", False) is True
        and enrollment["adb_serial"].startswith("emulator-")
    )
    # A live preview is narrower than general screenshot evidence: both the
    # local enrollment and this Run must opt in, and it remains emulator-only.
    # This prevents a copied Run contract from turning a physical device into a
    # visual stream.
    allow_live_preview = (
        allow_capture
        and enrollment.get("allow_emulator_live_preview", False) is True
        and mobile.get("live_preview") is True
    )
    adapter = MobileAssessmentAdapter(
        MobileAssessmentPolicy(
            device_serial=enrollment["adb_serial"],
            approved_packages=(package_name,),
            allow_runtime_observation=enrollment.get("allow_runtime_observation", False),
            allow_screenshot=allow_capture,
        ),
        adb,
        inspector=ApkInspector(os.environ.get("TEMPERA_AAPT_EXECUTABLE", "aapt")),
    )
    assessment = adapter.inspect_approved_application(package_name)
    if assessment.status == "completed" and "runtime_state" in plan.checks:
        runtime_observation = adapter.observe_approved_application_runtime(package_name)
        captures = ()
        if allow_capture and runtime_observation.status == "observed" and runtime_observation.foreground_observed is True:
            evidence_dir = Path(config_path).parent / "mobile" / "screens"
            capture = PlaywrightAndroidCapture().capture_foreground(
                enrollment["adb_serial"], evidence_dir,
            )
            _record_capture_progress(Path(config_path).parent, capture)
            if allow_live_preview and capture.status == "captured":
                capture = _capture_live_preview(
                    enrollment["adb_serial"], evidence_dir, Path(config_path).parent, capture,
                )
            captures = (capture,)
        assessment = MobileAssessmentResult(
            status=assessment.status, baseline=assessment.baseline, application=assessment.application,
            findings=assessment.findings, static_signals=assessment.static_signals,
            runtime_observation=runtime_observation, screen_captures=captures,
            evidence_kinds=(*assessment.evidence_kinds, "mobile_runtime_observation", *(("mobile_emulator_capture",) if captures else ())),
            error=assessment.error,
        )
    return _result(
        device_ref, package_name, assessment, plan,
        environment_id=config.get("environment_id"),
        verification_candidate_id=candidate_id,
    )


def _instruction(config: dict[str, Any]) -> str | None:
    goal = config.get("goal")
    if not isinstance(goal, dict):
        return None
    value = goal.get("description")
    return value if isinstance(value, str) else None


def _resolve_enrollment(device_ref: str, package_name: str) -> dict[str, Any]:
    """Resolve private local data, refusing all unregistered device/package pairs."""
    configured = os.environ.get("TEMPERA_MOBILE_ENROLLMENTS_FILE")
    if not configured:
        raise MobileRunConfigurationError("local mobile enrollment registry is not configured")
    registry = _read_json(Path(configured), "local mobile enrollment registry")
    entries = registry.get("enrollments") if isinstance(registry, dict) else None
    if not isinstance(entries, list):
        raise MobileRunConfigurationError("local mobile enrollment registry is invalid")
    matches = [
        item
        for item in entries
        if isinstance(item, dict)
        and item.get("device_ref") == device_ref
        and package_name in item.get("approved_packages", [])
    ]
    if len(matches) != 1:
        raise MobileRunConfigurationError("mobile device or package is not locally enrolled")
    serial = matches[0].get("adb_serial")
    if not isinstance(serial, str) or not serial.strip():
        raise MobileRunConfigurationError("local mobile enrollment is incomplete")
    runtime = matches[0].get("allow_runtime_observation") is True
    return {
        "adb_serial": serial,
        "allow_runtime_observation": runtime,
        # Screen evidence is intentionally opt-in, and only the capture bridge
        # separately permits emulator-* serials.
        "allow_emulator_capture": matches[0].get("allow_emulator_capture") is True,
        # Live preview needs a separate local consent from a still image.
        "allow_emulator_live_preview": matches[0].get("allow_emulator_live_preview") is True,
    }


def _capture_live_preview(serial: str, evidence_dir: Path, root: Path, latest: Any) -> Any:
    """Refresh an emulator preview briefly, retaining only the newest frame.

    This is not a video recorder.  The fixed window gives the Console enough
    time to visibly show the application lifecycle during a Run, while old
    images are deleted as soon as their replacement is available.
    """
    deadline = time.monotonic() + 8
    capture_client = PlaywrightAndroidCapture(timeout_seconds=8)
    while time.monotonic() < deadline:
        time.sleep(1)
        current = capture_client.capture_foreground(serial, evidence_dir)
        if current.status != "captured":
            continue
        _record_capture_progress(root, current, phase="live_preview")
        previous = evidence_dir / f"{latest.capture_id}.png"
        if previous != evidence_dir / f"{current.capture_id}.png":
            previous.unlink(missing_ok=True)
        latest = current
    return latest


def _record_capture_progress(root: Path, capture: Any, *, phase: str | None = None) -> None:
    """Publish only a capture reference while a local Run is still active."""
    row = {
        "event": "mobile_screen_capture",
        "agent_group": "mobile-assessment",
        "role": "worker",
        "session_id": "mobile-assessment",
        "kind": "agent",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "capture_id": capture.capture_id,
        "phase": phase or capture.phase,
        "status": capture.status,
        "content": "에뮬레이터 화면을 갱신했습니다." if (phase == "live_preview" and capture.status == "captured") else "에뮬레이터 앱 화면을 캡처했습니다." if capture.status == "captured" else "에뮬레이터 화면 캡처를 사용할 수 없습니다.",
    }
    progress = root / "mobile-progress.jsonl"
    with progress.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(row, ensure_ascii=False) + "\n")


def _read_json(path: Path, label: str) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MobileRunConfigurationError(f"{label} could not be read") from exc
    if not isinstance(value, dict):
        raise MobileRunConfigurationError(f"{label} is invalid")
    return value


def _result(
    device_ref: str,
    package_name: str,
    assessment: MobileAssessmentResult,
    plan: MobileInstructionPlan,
    *,
    environment_id: object = None,
    verification_candidate_id: object = None,
) -> dict[str, Any]:
    """Adapt a read-only profile into the existing Console Run result shape."""
    action = {
        "action_id": "mobile-app-profile-1",
        "action_type": "mobile_app_profile",
        "device_ref": device_ref,
        "package_name": package_name,
        "status": assessment.status,
    }
    complete = assessment.status == "completed"
    return {
        "engine": "tempera-mobile",
        "task_id": "mobile-app-profile",
        "status": "completed" if complete else "blocked" if assessment.status == "blocked" else "failed",
        "goal_met": complete,
        "termination_reason": None if complete else "mobile_profile_not_completed",
        "actions": [{"agent_group": "mobile-assessment", "action": action, "intent": "Approved mobile application profile"}],
        # Profile flags are review candidates; never turn them into verified vulnerabilities here.
        "facts": [f"Mobile application profile completed for approved package {package_name}"] if complete else [],
        "findings": [],
        "mobile_assessment": _assessment_view(
            assessment, plan,
            environment_id=environment_id,
            verification_candidate_id=verification_candidate_id,
        ),
        "error": assessment.error,
    }


def _clarification_result(
    device_ref: str,
    package_name: str,
    plan: MobileInstructionPlan,
) -> dict[str, Any]:
    return {
        "engine": "tempera-mobile",
        "task_id": "mobile-app-profile",
        "status": "blocked",
        "goal_met": False,
        "termination_reason": "mobile_instruction_needs_clarification",
        "actions": [],
        "facts": [],
        "findings": [],
        "mobile_assessment": {"status": "blocked", "requested_checks": [], "plan": plan.to_dict()},
        "error": "The mobile request did not map to an approved read-only check.",
    }


def _assessment_view(
    assessment: MobileAssessmentResult,
    plan: MobileInstructionPlan,
    *,
    environment_id: object = None,
    verification_candidate_id: object = None,
) -> dict[str, Any]:
    """Expose only observations relevant to the approved check subset."""
    raw = assessment.to_dict()
    application = raw.get("application") or {}
    observations: dict[str, Any] = {}
    field_by_check = {
        "backup_config": "allow_backup",
        "debuggable": "debuggable",
        "exported_components": "exported_components",
        "permissions": "requested_permissions",
        "target_sdk": "target_sdk",
    }
    for check, field in field_by_check.items():
        if check in plan.checks:
            observations[check] = application.get(field)
    finding_prefixes = {
        "backup_config": "mobile-allow-backup-",
        "debuggable": "mobile-debuggable-",
        "exported_components": "mobile-exported-component-",
        "target_sdk": "mobile-target-sdk-",
        "static_code": "mobile-client-side-secret-guard-",
    }
    result = {
        "status": assessment.status,
        "environment_id": environment_id if isinstance(environment_id, str) else None,
        "evidence_kinds": raw["evidence_kinds"],
        "requested_checks": list(plan.checks),
        "plan": plan.to_dict(),
        # This is the already-approved read-only manifest profile.  Keeping it
        # with the Run binds a later Gateway Safe Proof to the exact APK hash;
        # it contains only the opaque device reference and no app data.
        "application": application,
        "observations": observations,
        "static_signals": raw.get("static_signals", []) if "static_code" in plan.checks else [],
        "runtime_observation": raw.get("runtime_observation") if "runtime_state" in plan.checks else None,
        "screen_captures": raw.get("screen_captures", []) if "runtime_state" in plan.checks else [],
        "review_candidates": [
            {**finding, "recheck_available": finding["id"] in _RECHECKS}
            for finding in raw["findings"]
            if any(finding["id"].startswith(prefix) for check, prefix in finding_prefixes.items() if check in plan.checks)
        ],
    }
    static_candidate = next((
        finding["id"] for finding in raw["findings"]
        if finding["id"] == "mobile-client-side-secret-guard-review"
        and "static_code" in plan.checks
    ), None)
    if static_candidate is not None:
        # A mobile profile Run has no Gateway proof by itself.  Passing None
        # here is intentional: the verifier documents precisely what must be
        # supplied by the separate approved Safe Proof path before confirmation.
        result["verification"] = MobileVerificationEngine().evaluate(
            static_candidate, assessment.application, assessment.static_signals,
        ).to_dict()
    if verification_candidate_id in _RECHECKS:
        result["verification"] = _recheck_view(
            str(verification_candidate_id), application, assessment.status,
        )
    elif verification_candidate_id == _SAFE_PROOF_CANDIDATE:
        result["safe_proof_request"] = {
            "candidate_id": _SAFE_PROOF_CANDIDATE,
            "status": "awaiting_gateway",
            "reason": "A separately approved Gateway Safe Proof is required before confirmation.",
        }
    return result


def _recheck_view(candidate_id: str, application: dict[str, Any], assessment_status: str) -> dict[str, Any]:
    """Return a configuration recheck, never a vulnerability verdict.

    This second manifest read is deliberately a Safe Proof *precondition*: it
    corroborates that a setting is still present, but has no independent
    evidence of reachability, exploitability, impact, or customer intent.
    """
    check, confirmed_reason = _RECHECKS[candidate_id]
    observed = {
        "backup_config": application.get("allow_backup") is True,
        "debuggable": application.get("debuggable") is True,
        "exported_components": bool(application.get("exported_components")),
        "target_sdk": isinstance(application.get("target_sdk"), int) and application["target_sdk"] < 31,
    }[check]
    if assessment_status != "completed":
        return {
            "candidate_id": candidate_id,
            "status": "inconclusive",
            "vulnerability_verdict": "inconclusive",
            "reason": "The read-only recheck did not complete.",
            "limitations": ["No vulnerability is confirmed when the configuration cannot be re-read."],
        }
    if not observed:
        return {
            "candidate_id": candidate_id,
            "status": "configuration_refuted",
            "vulnerability_verdict": "not_verified",
            "reason": "The candidate configuration was not present in the rechecked packaged manifest.",
            "limitations": ["This only refutes the original configuration observation."],
        }
    return {
        "candidate_id": candidate_id,
        "status": "configuration_confirmed",
        "vulnerability_verdict": "inconclusive",
        "reason": confirmed_reason,
        "risk_hypothesis": {
            "status": "review_required",
            **_RISK_HYPOTHESES[candidate_id],
        },
        "limitations": [
            "A packaged-manifest setting alone does not prove exploitability or impact.",
            "Independent evidence and an approved Safe Proof are required before a vulnerability can be confirmed.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a privacy-preserving approved Android package profile")
    parser.add_argument("config", type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        result = run_profile(args.config)
    except MobileRunConfigurationError as exc:
        result = {
            "engine": "tempera-mobile",
            "task_id": "mobile-app-profile",
            "status": "failed",
            "goal_met": False,
            "actions": [],
            "facts": [],
            "findings": [],
            "error": str(exc),
        }
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
