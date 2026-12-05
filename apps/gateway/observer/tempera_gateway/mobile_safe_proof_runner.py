"""Run one deployment-approved mobile Safe Proof and seal its Gateway evidence.

This entry point has no Android package logic, class names, or user supplied
commands.  A deployment administrator supplies a pre-reviewed Frida script,
the approved package binding, and the expected non-sensitive marker through
the container environment.  The marker is hashed by ``collect_mobile_safe_proof``
and is never written to the Console result or process output.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import queue
import re
import time
from typing import Any

from .evidence import EvidenceStore
from .mobile_proof import MobileSafeProofRequest, collect_mobile_safe_proof
from .seal import seal_export


_PACKAGE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+$")
_IDENTIFIER = re.compile(r"^[a-z][a-z0-9_-]{2,80}$")
_MARKER = re.compile(r"^[A-Za-z0-9._:-]{3,160}$")
_SAFE_FAILURE_REASONS = {
    "profile_invalid",
    "runtime_unavailable",
    "marker_timeout",
    "collector_error",
}


@dataclass(frozen=True)
class _Profile:
    candidate_id: str
    package_name: str
    method_id: str
    marker: str
    script_path: Path
    frida_address: str
    timeout_seconds: int


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise ValueError(f"{name} is required")
    return value


def _profile() -> _Profile:
    candidate_id = _required("TEMPERA_MOBILE_SAFE_PROOF_CANDIDATE_ID")
    package_name = _required("TEMPERA_MOBILE_SAFE_PROOF_PACKAGE")
    method_id = _required("TEMPERA_MOBILE_SAFE_PROOF_METHOD_ID")
    marker = _required("TEMPERA_MOBILE_SAFE_PROOF_MARKER")
    script_path = Path(_required("TEMPERA_MOBILE_SAFE_PROOF_SCRIPT"))
    frida_address = _required("TEMPERA_MOBILE_FRIDA_ADDRESS")
    try:
        timeout_seconds = int(os.environ.get("TEMPERA_MOBILE_SAFE_PROOF_TIMEOUT_SECONDS", "30"))
    except ValueError as exc:
        raise ValueError("TEMPERA_MOBILE_SAFE_PROOF_TIMEOUT_SECONDS is invalid") from exc
    if not _IDENTIFIER.fullmatch(candidate_id) or not _PACKAGE.fullmatch(package_name):
        raise ValueError("mobile Safe Proof profile is invalid")
    if not _IDENTIFIER.fullmatch(method_id) or not _MARKER.fullmatch(marker):
        raise ValueError("mobile Safe Proof profile is invalid")
    if not script_path.is_file() or not 1 <= timeout_seconds <= 60:
        raise ValueError("mobile Safe Proof profile is unavailable")
    return _Profile(candidate_id, package_name, method_id, marker, script_path, frida_address, timeout_seconds)


def _receive_marker(profile: _Profile) -> str:
    """Return only the configured marker from a local, pre-approved script."""
    try:
        import frida  # Installed only by the mobile Compose overlay.
    except ImportError as exc:  # pragma: no cover - deployment dependency
        raise RuntimeError("mobile Safe Proof runtime is unavailable") from exc

    received: queue.Queue[str] = queue.Queue(maxsize=1)

    def on_message(message: dict[str, Any], _data: bytes | None) -> None:
        """Accept only the reviewed script's non-sensitive success marker.

        Deployment profiles may use either the compact string form or the
        explicit ``{type: "safe-proof", value: ...}`` form.  Both forms are
        matched against the configured marker before anything is queued, so
        arbitrary Frida messages and app data remain unusable as proof.
        """
        payload = message.get("payload")
        is_expected_string = payload == profile.marker
        is_expected_event = (
            isinstance(payload, dict)
            and payload.get("type") == "safe-proof"
            and payload.get("value") == profile.marker
            and set(payload).issubset({"type", "value"})
        )
        if message.get("type") == "send" and (is_expected_string or is_expected_event):
            try:
                received.put_nowait(profile.marker)
            except queue.Full:
                pass

    device = frida.get_device_manager().add_remote_device(profile.frida_address)
    # A normal mobile profile may have foregrounded the approved app before
    # the Gateway proof starts.  Safe Proof needs to install its reviewed hook
    # before the app's guard code runs, so restart only this profile-bound
    # package when it is already running.
    for process in device.enumerate_processes():
        if process.name == profile.package_name:
            device.kill(process.pid)
            time.sleep(0.15)
            break
    pid = device.spawn([profile.package_name])
    session = device.attach(pid)
    script = session.create_script(profile.script_path.read_text(encoding="utf-8"))
    script.on("message", on_message)
    try:
        script.load()
        device.resume(pid)
        return received.get(timeout=profile.timeout_seconds)
    finally:
        script.unload()
        session.detach()


def _write_failure_status(export_dir: Path, reason: str) -> None:
    """Write a non-sensitive diagnostic code for the Console.

    This deliberately does not serialize exception messages, command output,
    application memory, or a marker value.  The status is only useful for
    deciding whether an operator should repair the deployment or retry a
    separately approved proof.
    """
    if reason not in _SAFE_FAILURE_REASONS:
        reason = "collector_error"
    export_dir.mkdir(parents=True, exist_ok=True)
    (export_dir / "safe-proof-status.json").write_text(
        json.dumps({"status": "failed", "reason": reason}, sort_keys=True),
        encoding="utf-8",
    )


def run_safe_proof(*, run_id: str, apk_sha256: str, export_dir: Path) -> None:
    """Run and seal one deployment-approved proof in the current process.

    The host bridge uses this entry point after validating the same deployment
    profile at startup.  Keeping it in-process avoids losing the approved
    Gateway environment across a Windows child-process boundary.
    """
    try:
        profile = _profile()
    except ValueError:
        _write_failure_status(export_dir, "profile_invalid")
        raise

    try:
        evidence_root = export_dir.parent / "gateway-native-evidence"
        store = EvidenceStore(evidence_root, run_id, upstream="mobile-safe-proof")
        store.initialize()
        collect_mobile_safe_proof(
            store,
            MobileSafeProofRequest(
                candidate_id=profile.candidate_id,
                package_name=profile.package_name,
                apk_sha256=apk_sha256,
                method_id=profile.method_id,
            ),
            next_sequence=0,
            receive_transient_value=lambda: _receive_marker(profile),
        )
        store.finalize()
        seal_export(store.run_dir, export_dir)
    except queue.Empty:
        _write_failure_status(export_dir, "marker_timeout")
        raise
    except RuntimeError:
        _write_failure_status(export_dir, "runtime_unavailable")
        raise
    except ValueError:
        _write_failure_status(export_dir, "collector_error")
        raise
    except Exception:
        _write_failure_status(export_dir, "collector_error")
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a deployment-approved mobile Gateway Safe Proof")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--apk-sha256", required=True)
    parser.add_argument("--export-dir", type=Path, required=True)
    args = parser.parse_args()
    run_safe_proof(run_id=args.run_id, apk_sha256=args.apk_sha256, export_dir=args.export_dir)


if __name__ == "__main__":
    main()
