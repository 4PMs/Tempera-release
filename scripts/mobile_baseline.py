"""Run Tempera's minimal, privacy-preserving Android posture assessment.

The enrolled serial is read from the local process environment so it never has
to be written to a Run document, source file, or command-line history.
"""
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
from tempera.router.execution_grant import ExecutionGrantIssuer
from tempera.router.executor_router import ExecutorRouter
from tempera.state.agent_state import ActionProposal


def main() -> int:
    serial = os.environ.get("TEMPERA_MOBILE_ADB_SERIAL", "").strip()
    if not serial:
        print("TEMPERA_MOBILE_ADB_SERIAL must contain the locally approved ADB serial.", file=sys.stderr)
        return 2
    executable = os.environ.get("TEMPERA_ADB_EXECUTABLE", "adb")
    policy = MobileAssessmentPolicy(device_serial=serial)
    adapter = MobileAssessmentAdapter(policy, AdbTransport(executable))
    issuer = ExecutionGrantIssuer()
    router = ExecutorRouter(
        HttpExecutor(),
        execution_grant_issuer=issuer,
        executor_bindings=(
            ExecutorBinding(
                action_type="mobile_device_baseline",
                executor=MobileAssessmentExecutor({policy.device.reference: adapter}),
                authorization_factory=lambda action, approval_id, token: object(),
            ),
        ),
    )
    action = ActionProposal(
        action_type="mobile_device_baseline",
        device_ref=policy.device.reference,
        reason="Collect approved Android device posture baseline",
    )
    dispatched = router.execute(action, execution_grant=issuer.issue(action))
    assessment = dispatched.get("response", {}).get("assessment")
    print(json.dumps(assessment or {"status": "failed", "error": dispatched.get("error")}, ensure_ascii=False, indent=2, default=str))
    return 0 if dispatched.get("error") is None else 1


if __name__ == "__main__":
    raise SystemExit(main())
