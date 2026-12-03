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
from pathlib import Path
from typing import Any

from .adapter import MobileAssessmentAdapter
from .adb import AdbTransport
from .apk import ApkInspector
from .contracts import MobileAssessmentPolicy, MobileAssessmentResult
from .instructions import MobileInstructionPlan, plan_mobile_instruction, validate_proposed_checks


class MobileRunConfigurationError(ValueError):
    """The local mobile Run contract or enrollment registry is unusable."""


def run_profile(config_path: str | Path) -> dict[str, Any]:
    """Run the one approved package profile named in an agent config."""
    config = _read_json(Path(config_path), "mobile Run configuration")
    mobile = config.get("mobile")
    if not isinstance(mobile, dict):
        raise MobileRunConfigurationError("mobile Run configuration is missing")
    device_ref = mobile.get("device_ref")
    package_name = mobile.get("package_name")
    if not isinstance(device_ref, str) or not device_ref.startswith("android-"):
        raise MobileRunConfigurationError("mobile device reference is invalid")
    if not isinstance(package_name, str) or not package_name:
        raise MobileRunConfigurationError("mobile package name is invalid")

    try:
        plan = (
            validate_proposed_checks(mobile["check_ids"])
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
    adapter = MobileAssessmentAdapter(
        MobileAssessmentPolicy(
            device_serial=enrollment["adb_serial"],
            approved_packages=(package_name,),
        ),
        adb,
        inspector=ApkInspector(os.environ.get("TEMPERA_AAPT_EXECUTABLE", "aapt")),
    )
    assessment = adapter.inspect_approved_application(package_name)
    return _result(device_ref, package_name, assessment, plan)


def _instruction(config: dict[str, Any]) -> str | None:
    goal = config.get("goal")
    if not isinstance(goal, dict):
        return None
    value = goal.get("description")
    return value if isinstance(value, str) else None


def _resolve_enrollment(device_ref: str, package_name: str) -> dict[str, str]:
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
    return {"adb_serial": serial}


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
        "mobile_assessment": _assessment_view(assessment, plan),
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


def _assessment_view(assessment: MobileAssessmentResult, plan: MobileInstructionPlan) -> dict[str, Any]:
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
    }
    return {
        "status": assessment.status,
        "evidence_kinds": raw["evidence_kinds"],
        "requested_checks": list(plan.checks),
        "plan": plan.to_dict(),
        "observations": observations,
        "review_candidates": [
            finding for finding in raw["findings"]
            if any(finding["id"].startswith(prefix) for check, prefix in finding_prefixes.items() if check in plan.checks)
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
