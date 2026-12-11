"""Console view of one mobile Run's read-only profile, laid out like a static-analysis report.

The sections follow the familiar mobile static-analysis report (application information, manifest analysis, permissions,
exported components, code signals) and every row carries one of four ratings: high, warning, info or secure.  Ratings are
derived here from the manifest values the Runner already collected; nothing on the device is read again.  The raw ADB serial
never reaches this module: the Runner result holds only the opaque device reference.
"""
from __future__ import annotations

from typing import Any

# Permissions Android itself classes as dangerous (runtime-granted); anything else is listed as normal.
_DANGEROUS_PERMISSIONS = frozenset({
    "READ_SMS", "SEND_SMS", "RECEIVE_SMS", "READ_CONTACTS", "WRITE_CONTACTS", "READ_CALL_LOG", "WRITE_CALL_LOG",
    "CALL_PHONE", "READ_PHONE_STATE", "RECORD_AUDIO", "CAMERA", "ACCESS_FINE_LOCATION", "ACCESS_COARSE_LOCATION",
    "ACCESS_BACKGROUND_LOCATION", "READ_EXTERNAL_STORAGE", "WRITE_EXTERNAL_STORAGE", "READ_CALENDAR", "WRITE_CALENDAR",
    "BODY_SENSORS", "READ_MEDIA_IMAGES", "READ_MEDIA_VIDEO", "READ_MEDIA_AUDIO", "GET_ACCOUNTS",
})
_SEVERITY_ORDER = {"high": 0, "warning": 1, "info": 2, "secure": 3}
_STATIC_SIGNALS = {
    "secret_handling": ("warning", "코드에 시크릿 또는 검증 처리 흔적이 있습니다"),
    "root_tamper_detection": ("info", "코드에 루팅·변조 탐지 흔적이 있습니다"),
}


def _row(row_id: str, severity: str, title: str, detail: str) -> dict[str, str]:
    return {"id": row_id, "severity": severity, "title": title, "detail": detail}


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _manifest_rows(app: dict[str, Any], requested: set[str]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    if "backup_config" in requested:
        backup = app.get("allow_backup")
        if backup is True:
            rows.append(_row("allow_backup", "warning", "앱 데이터를 백업할 수 있습니다",
                             "android:allowBackup이 켜져 있습니다. 앱이 민감 데이터를 저장한다면 백업 경로로 복사될 수 있습니다."))
        elif backup is False:
            rows.append(_row("allow_backup", "secure", "앱 데이터 백업이 꺼져 있습니다", "android:allowBackup=false"))
    if "debuggable" in requested:
        debuggable = app.get("debuggable")
        if debuggable is True:
            rows.append(_row("debuggable", "high", "디버그 가능 상태로 빌드되었습니다",
                             "android:debuggable=true인 앱은 디버거를 붙여 내부 동작과 메모리를 볼 수 있습니다."))
        else:
            rows.append(_row("debuggable", "secure", "디버그 불가 상태입니다",
                             "android:debuggable이 선언되지 않았거나 false입니다."))
    if "target_sdk" in requested:
        target, minimum = _int(app.get("target_sdk")), _int(app.get("min_sdk"))
        if target is not None:
            if target < 28:
                rows.append(_row("target_sdk", "high", f"대상 SDK {target}: 최신 보호 기능이 적용되지 않습니다",
                                 "API 28 미만을 대상으로 한 앱은 평문 통신 차단 등 최근 플랫폼 보호를 받지 못합니다."))
            elif target < 31:
                rows.append(_row("target_sdk", "warning", f"대상 SDK {target}: 최신 보호 기능 일부가 적용되지 않습니다",
                                 "API 31 이상에서 강화된 컴포넌트 노출 규칙 등이 이 앱에는 적용되지 않습니다."))
            else:
                rows.append(_row("target_sdk", "secure", f"대상 SDK {target}", "최근 플랫폼 보호 기능을 대상으로 한 앱입니다."))
        if minimum is not None and minimum < 23:
            rows.append(_row("min_sdk", "warning", f"최소 SDK {minimum}: 보안 패치가 끊긴 Android에도 설치됩니다",
                             "오래된 Android 버전은 알려진 취약점이 패치되지 않은 채 남아 있을 수 있습니다."))
    return rows


def _components(app: dict[str, Any]) -> list[dict[str, str]]:
    shown = []
    for item in app.get("exported_components") or []:
        if isinstance(item, str):
            shown.append({"name": item, "kind": ""})
        elif isinstance(item, dict) and isinstance(item.get("name"), str):
            shown.append({"name": item["name"], "kind": str(item.get("type") or item.get("kind") or "")})
    return shown


def _permissions(app: dict[str, Any]) -> list[dict[str, str]]:
    shown = []
    for item in app.get("requested_permissions") or []:
        if isinstance(item, str):
            level = "warning" if item.rsplit(".", 1)[-1] in _DANGEROUS_PERMISSIONS else "info"
            shown.append({"name": item, "severity": level})
    return sorted(shown, key=lambda row: (_SEVERITY_ORDER[row["severity"]], row["name"]))


def build_mobile_report(result: Any) -> dict[str, Any] | None:
    """The report for a Runner result, or None when the Run is not a mobile Run."""
    assessment = result.get("mobile_assessment") if isinstance(result, dict) else None
    if not isinstance(assessment, dict):
        return None
    app = assessment.get("application") if isinstance(assessment.get("application"), dict) else {}
    requested = {item for item in assessment.get("requested_checks") or [] if isinstance(item, str)}
    components, permissions = _components(app), _permissions(app)
    manifest = _manifest_rows(app, requested)
    if "exported_components" in requested:
        manifest.append(_row(
            "exported_components", "warning" if components else "secure",
            f"외부에 노출된 컴포넌트 {len(components)}개" if components else "외부에 노출된 컴포넌트가 없습니다",
            "다른 앱이 접근 제어 없이 호출할 수 있는지 확인이 필요합니다." if components else "명시적으로 export된 컴포넌트가 없습니다."))
    if "permissions" in requested:
        risky = sum(1 for row in permissions if row["severity"] == "warning")
        manifest.append(_row("permissions", "warning" if risky else "info", f"요청 권한 {len(permissions)}개 (위험 권한 {risky}개)",
                             "위험 권한은 사용자 승인이 필요한 권한입니다."))
    code = []
    for signal in assessment.get("static_signals") or []:
        if not isinstance(signal, dict):
            continue
        severity, title = _STATIC_SIGNALS.get(signal.get("category"), ("info", str(signal.get("summary") or "")))
        code.append({**_row(str(signal.get("id") or signal.get("category") or ""), severity, title, str(signal.get("summary") or "")),
                     "evidence_count": _int(signal.get("evidence_count")) or 0})
    manifest.sort(key=lambda row: _SEVERITY_ORDER[row["severity"]])
    code.sort(key=lambda row: _SEVERITY_ORDER[row["severity"]])
    candidates = [
        {"id": str(item["id"]), "title": str(item.get("title") or item["id"]), "status": str(item.get("status") or ""),
         "rationale": str(item.get("rationale") or ""), "recheck_available": item.get("recheck_available") is True}
        for item in assessment.get("review_candidates") or [] if isinstance(item, dict) and isinstance(item.get("id"), str)
    ]
    verification = assessment.get("verification") if isinstance(assessment.get("verification"), dict) else None
    counts = {level: sum(1 for row in (*manifest, *code) if row["severity"] == level) for level in _SEVERITY_ORDER}
    device = app.get("device") if isinstance(app.get("device"), dict) else {}
    runtime = assessment.get("runtime_observation") if isinstance(assessment.get("runtime_observation"), dict) else {}
    return {
        "schema": "tempera.console.mobile-report.v1",
        "status": assessment.get("status"),
        "app": {
            "package_name": app.get("package_name"), "version_name": app.get("version_name"),
            "min_sdk": _int(app.get("min_sdk")), "target_sdk": _int(app.get("target_sdk")),
            "apk_sha256": app.get("apk_sha256"), "device_ref": device.get("reference"),
        },
        "checks": sorted(requested),
        "counts": counts,
        "manifest": manifest,
        "permissions": permissions,
        "components": components,
        "code": code,
        "runtime": {"status": runtime.get("status"), "launched": runtime.get("launch_requested") is True,
                    "foreground_observed": runtime.get("foreground_observed") is True} if runtime else None,
        "captures": [str(item["capture_id"]) for item in assessment.get("screen_captures") or []
                     if isinstance(item, dict) and isinstance(item.get("capture_id"), str)],
        "review_candidates": candidates,
        "verification": ({"candidate_id": verification.get("candidate_id"), "status": verification.get("status"),
                          "verdict": verification.get("vulnerability_verdict"), "reason": verification.get("reason"),
                          "missing_evidence": [str(x) for x in verification.get("missing_evidence") or []]}
                         if verification else None),
    }
