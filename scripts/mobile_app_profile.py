"""Run Tempera's approved-package Android manifest profile locally."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AGENT_SRC = ROOT / "packages" / "tempera-agent" / "src"
if str(AGENT_SRC) not in sys.path:
    sys.path.insert(0, str(AGENT_SRC))

from tempera.executor.http_executor import HttpExecutor
from tempera.executor.protocol import ExecutorBinding
from tempera.mobile import (
    MobileAssessmentAdapter,
    MobileAssessmentExecutor,
    MobileAssessmentPolicy,
)
from tempera.mobile.adb import AdbTransport
from tempera.mobile.apk import ApkInspector
from tempera.router.execution_grant import ExecutionGrantIssuer
from tempera.router.executor_router import ExecutorRouter
from tempera.state.agent_state import ActionProposal


def main() -> int:
    serial = os.environ.get("TEMPERA_MOBILE_ADB_SERIAL", "").strip()
    package_name = os.environ.get("TEMPERA_MOBILE_APPROVED_PACKAGE", "").strip()
    if not serial or not package_name:
        print(
            "TEMPERA_MOBILE_ADB_SERIAL and TEMPERA_MOBILE_APPROVED_PACKAGE are required.",
            file=sys.stderr,
        )
        return 2
    adapter = MobileAssessmentAdapter(
        MobileAssessmentPolicy(
            device_serial=serial,
            approved_packages=(package_name,),
        ),
        AdbTransport(os.environ.get("TEMPERA_ADB_EXECUTABLE", "adb")),
        inspector=ApkInspector(os.environ.get("TEMPERA_AAPT_EXECUTABLE", "aapt")),
    )
    issuer = ExecutionGrantIssuer()
    router = ExecutorRouter(
        HttpExecutor(),
        execution_grant_issuer=issuer,
        executor_bindings=(
            ExecutorBinding(
                action_type="mobile_app_profile",
                executor=MobileAssessmentExecutor({adapter.device_ref: adapter}),
                authorization_factory=lambda action, approval_id, token: object(),
            ),
        ),
    )
    action = ActionProposal(
        action_type="mobile_app_profile",
        device_ref=adapter.device_ref,
        package_name=package_name,
        reason="Inspect approved Android application manifest",
    )
    result = router.execute(action, execution_grant=issuer.issue(action))
    assessment = result.get("response", {}).get("assessment")
    print(json.dumps(assessment or {"status": "failed", "error": result.get("error")}, ensure_ascii=False, indent=2))
    return 0 if result.get("error") is None else 1


if __name__ == "__main__":
    raise SystemExit(main())
