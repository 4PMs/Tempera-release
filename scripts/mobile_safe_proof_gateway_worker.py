"""Host-owned worker for the Docker Console mobile Safe Proof bridge.

Run this only on the controlled host that owns the approved emulator and
Frida runtime.  It never accepts a browser command, ADB serial, script path,
or Android package from a request: those remain deployment-owned environment
settings consumed by ``mobile_safe_proof_runner``.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time

from tempera_gateway.mobile_safe_proof_runner import _profile, run_safe_proof


_CANDIDATE = "mobile-client-side-secret-guard-review"


def _request(path: Path) -> tuple[str, str] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        run_id = value.get("run_id")
        apk_sha256 = value.get("apk_sha256")
    except (OSError, ValueError):
        return None
    if value.get("candidate_id") != _CANDIDATE or not isinstance(run_id, str) or not isinstance(apk_sha256, str):
        return None
    return run_id, apk_sha256


def _handle(request_path: Path, bridge_dir: Path) -> None:
    request = _request(request_path)
    if request is None:
        return
    run_id, apk_sha256 = request
    export_dir = bridge_dir / "exports" / run_id
    if (export_dir / "manifest.json").is_file() or (export_dir / "safe-proof-status.json").is_file():
        return
    if export_dir.exists():
        try:
            # Some shared-folder implementations materialize an empty target
            # directory while the Console polls it.  A sealed export must
            # create its target atomically, so remove only this provably empty
            # placeholder; never replace a directory containing evidence.
            export_dir.rmdir()
        except OSError:
            return
    try:
        run_safe_proof(run_id=run_id, apk_sha256=apk_sha256, export_dir=export_dir)
    except Exception as exc:
        # The runner writes a whitelisted status code.  The worker must remain
        # alive so later, independently approved requests are still handled.
        # Only the exception class is written to the host log; no process,
        # application, screen, or proof data is logged.
        print(f"safe-proof failed: {type(exc).__name__}", file=sys.stderr, flush=True)
        return


def main() -> None:
    parser = argparse.ArgumentParser(description="Run deployment-approved mobile Safe Proof requests on the host Gateway")
    parser.add_argument("--bridge-dir", type=Path, required=True)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    # Fail before accepting any Console request when the deployment-owned
    # profile is invalid.  This avoids producing a misleading per-Run
    # ``profile_invalid`` result solely because the host worker was launched
    # without its required environment.
    _profile()
    request_dir = args.bridge_dir / "requests"
    request_dir.mkdir(parents=True, exist_ok=True)
    while True:
        for request_path in sorted(request_dir.glob("*.json")):
            _handle(request_path, args.bridge_dir)
        if args.once:
            return
        time.sleep(0.25)


if __name__ == "__main__":
    main()
