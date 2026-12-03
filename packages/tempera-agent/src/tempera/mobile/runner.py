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

    enrollment = _resolve_enrollment(device_ref, package_name)
    adapter = MobileAssessmentAdapter(
        MobileAssessmentPolicy(
            device_serial=enrollment["adb_serial"],
            approved_packages=(package_name,),
        ),
        AdbTransport(os.environ.get("TEMPERA_ADB_EXECUTABLE", "adb")),
        inspector=ApkInspector(os.environ.get("TEMPERA_AAPT_EXECUTABLE", "aapt")),
    )
    assessment = adapter.inspect_approved_application(package_name)
    return _result(device_ref, package_name, assessment)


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
        "mobile_assessment": assessment.to_dict(),
        "error": assessment.error,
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
