"""Request one deployment-configured Gateway Safe Proof for a mobile Run.

The Console never accepts a command, script, class name, or ADB identifier
from a user. A deployment administrator may register one trusted Gateway
collector command in the process environment. The command receives only the
Run binding values required to create a sealed export.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
from typing import Any


CLIENT_SIDE_GUARD = "mobile-client-side-secret-guard-review"
_COMMAND_ENV = "TEMPERA_MOBILE_SAFE_PROOF_COMMAND"
_BRIDGE_ENV = "TEMPERA_MOBILE_SAFE_PROOF_BRIDGE_DIR"
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_SAFE_COLLECTOR_FAILURES = {
    "profile_invalid",
    "runtime_unavailable",
    "marker_timeout",
    "collector_error",
}
_RUNTIME_CRASH_RETURN_CODES = {139, -11}


def _collector_failure(export_dir: Path) -> dict[str, object]:
    """Return a whitelisted deployment diagnostic, never collector output."""
    status_path = export_dir / "safe-proof-status.json"
    try:
        status = json.loads(status_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"status": "failed", "reason": "collector_failed"}
    reason = status.get("reason") if isinstance(status, dict) else None
    if reason in _SAFE_COLLECTOR_FAILURES:
        return {"status": "failed", "reason": f"collector_{reason}"}
    return {"status": "failed", "reason": "collector_failed"}


def _request_host_gateway_proof(
    bridge_dir: Path, root: Path, run_id: str, apk_sha256: str
) -> dict[str, object]:
    """Exchange an allowlisted proof request with a host-owned Gateway worker.

    Docker Desktop cannot reliably run the native Frida binding used by the
    approved mobile proof on every host.  The Console therefore exchanges a
    small, non-sensitive request/result bundle with a separately deployed
    host Gateway.  This is a file contract, not a browser API: the Console
    writes only the Run binding and accepts only a sealed export back.
    """
    request_dir = bridge_dir / "requests"
    export_dir = bridge_dir / "exports" / run_id
    try:
        request_dir.mkdir(parents=True, exist_ok=True)
        request = request_dir / f"{run_id}.json"
        if not request.exists():
            temporary = request.with_suffix(".tmp")
            temporary.write_text(json.dumps({
                "run_id": run_id,
                "candidate_id": CLIENT_SIDE_GUARD,
                "apk_sha256": apk_sha256,
            }, sort_keys=True), encoding="utf-8")
            os.replace(temporary, request)
    except OSError:
        return {"status": "failed", "reason": "gateway_bridge_unavailable"}

    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        status_path = export_dir / "safe-proof-status.json"
        if status_path.is_file():
            return _collector_failure(export_dir)
        manifest_path = export_dir / "manifest.json"
        events_path = export_dir / "events.jsonl"
        if manifest_path.is_file() and events_path.is_file():
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                if not isinstance(manifest, dict) or manifest.get("run_id") != run_id or manifest.get("independent") is not True:
                    return {"status": "failed", "reason": "sealed_export_invalid"}
                destination = root / "gateway-export"
                destination.mkdir(parents=True, exist_ok=True)
                shutil.copy2(manifest_path, destination / "manifest.json")
                shutil.copy2(events_path, destination / "events.jsonl")
            except (OSError, ValueError):
                return {"status": "failed", "reason": "sealed_export_invalid"}
            return {"status": "sealed"}
        time.sleep(0.25)
    return {"status": "awaiting_gateway", "reason": "gateway_bridge_pending"}


def request_configured_safe_proof(
    root: Path,
    run_id: str,
    config: dict[str, Any],
    result: dict[str, Any],
) -> dict[str, object] | None:
    """Invoke the trusted collector only for one explicitly requested candidate.

    The collector is a separately deployed Gateway process. Its stdout and
    stderr are deliberately not retained: a proof is accepted only through
    the sealed Gateway export it writes, never through process output.
    """
    mobile = config.get("mobile") if isinstance(config.get("mobile"), dict) else {}
    if mobile.get("verification_candidate_id") != CLIENT_SIDE_GUARD:
        return None
    assessment = result.get("mobile_assessment") if isinstance(result.get("mobile_assessment"), dict) else {}
    application = assessment.get("application") if isinstance(assessment.get("application"), dict) else {}
    candidates = assessment.get("review_candidates") if isinstance(assessment.get("review_candidates"), list) else []
    if not any(isinstance(row, dict) and row.get("id") == CLIENT_SIDE_GUARD for row in candidates):
        return {"status": "not_eligible", "reason": "candidate_not_present"}
    apk_sha256 = application.get("apk_sha256")
    if not isinstance(apk_sha256, str) or not _SHA256.fullmatch(apk_sha256):
        return {"status": "not_eligible", "reason": "apk_hash_missing"}
    bridge_value = os.environ.get(_BRIDGE_ENV, "").strip()
    if bridge_value:
        bridge_dir = Path(bridge_value)
        if not bridge_dir.is_absolute() or not bridge_dir.is_dir():
            return {"status": "failed", "reason": "gateway_bridge_unavailable"}
        return _request_host_gateway_proof(bridge_dir, root, run_id, apk_sha256)
    configured = os.environ.get(_COMMAND_ENV, "").strip()
    if not configured:
        return {"status": "awaiting_gateway", "reason": "collector_not_configured"}
    try:
        command = json.loads(configured)
    except json.JSONDecodeError:
        return {"status": "failed", "reason": "collector_command_invalid"}
    if (not isinstance(command, list) or not command or len(command) > 16
            or any(not isinstance(part, str) or not part for part in command)):
        return {"status": "failed", "reason": "collector_command_invalid"}

    export_dir = root / "gateway-export"
    try:
        completed = subprocess.run(
            [*command, "--run-id", run_id, "--apk-sha256", apk_sha256, "--export-dir", str(export_dir)],
            cwd=str(root),
            env=os.environ.copy(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=75,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {"status": "failed", "reason": "collector_unavailable"}
    if completed.returncode != 0:
        # A native collector can terminate before it has a chance to write a
        # status file (for example, a platform-specific Frida crash).  This is
        # still not proof and must remain distinguishable from a missing
        # deployment profile without retaining a native crash dump.
        if completed.returncode in _RUNTIME_CRASH_RETURN_CODES:
            return {"status": "failed", "reason": "collector_runtime_crashed"}
        return _collector_failure(export_dir)
    manifest_path = export_dir / "manifest.json"
    events_path = export_dir / "events.jsonl"
    if not manifest_path.is_file() or not events_path.is_file():
        return {"status": "failed", "reason": "sealed_export_missing"}
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"status": "failed", "reason": "sealed_export_invalid"}
    if not isinstance(manifest, dict) or manifest.get("run_id") != run_id or manifest.get("independent") is not True:
        return {"status": "failed", "reason": "sealed_export_invalid"}
    return {"status": "sealed"}
