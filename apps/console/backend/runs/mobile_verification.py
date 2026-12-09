"""Apply a sealed independent Gateway observation to a mobile Run result."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from tempera.mobile.gateway import read_mobile_safe_proof
from tempera.mobile.verification import MobileVerificationEngine


def apply_gateway_verdict(result: dict[str, Any], root: Path, run_id: str) -> None:
    """Update only the mobile static candidate after Gateway evidence is sealed.

    The function is intentionally a no-op for non-mobile Runs and for every
    candidate other than the explicit client-side guard hypothesis.  It cannot
    create evidence or upgrade a verdict without the Gateway's own event.
    """
    assessment = result.get("mobile_assessment")
    if not isinstance(assessment, dict):
        return
    candidate = next((item for item in assessment.get("review_candidates", [])
                      if isinstance(item, dict) and item.get("id") == "mobile-client-side-secret-guard-review"), None)
    application = assessment.get("application")
    if candidate is None or not isinstance(application, dict):
        return
    apk_sha256 = application.get("apk_sha256")
    if not isinstance(apk_sha256, str):
        return
    from tempera.mobile.contracts import MobileApplicationProfile, MobileDeviceRef, MobileStaticSignal

    try:
        profile = MobileApplicationProfile(
            device=MobileDeviceRef(str(application["device"]["reference"])),
            package_name=str(application["package_name"]), version_name=application.get("version_name"),
            min_sdk=application.get("min_sdk"), target_sdk=application.get("target_sdk"),
            allow_backup=application.get("allow_backup"), debuggable=application.get("debuggable"),
            exported_components=tuple(application.get("exported_components") or ()),
            requested_permissions=tuple(application.get("requested_permissions") or ()), apk_sha256=apk_sha256,
        )
        signals = tuple(MobileStaticSignal(**item) for item in assessment.get("static_signals", []) if isinstance(item, dict))
    except (KeyError, TypeError, ValueError):
        return
    evidence = read_mobile_safe_proof(
        root / "gateway-export", run_id=run_id, candidate_id=candidate["id"], apk_sha256=apk_sha256,
    )
    assessment["verification"] = MobileVerificationEngine().evaluate(
        candidate["id"], profile, signals, evidence,
    ).to_dict()
