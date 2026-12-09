"""ExecutorRouter binding for the constrained Android baseline adapter."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from tempera.executor.protocol import RouterAuthorizedExecutor
from tempera.state.agent_state import ActionProposal

from .adapter import MobileAssessmentAdapter


class MobileAssessmentExecutor(RouterAuthorizedExecutor):
    """Resolve only an opaque enrolled device reference to a local adapter."""

    def __init__(self, adapters: Mapping[str, MobileAssessmentAdapter]) -> None:
        super().__init__()
        self._adapters = dict(adapters)

    def _execute_authorized(self, action: ActionProposal) -> dict[str, Any]:
        device_ref = action.device_ref
        if action.action_type not in {"mobile_device_baseline", "mobile_app_profile"}:
            return self._result(action, error="MobileAssessmentExecutor only supports approved mobile read-only actions")
        adapter = self._adapters.get(device_ref)
        if adapter is None:
            return self._result(action, error="unrecognized or unenrolled mobile device reference")
        assessment = (
            adapter.collect_baseline()
            if action.action_type == "mobile_device_baseline"
            else adapter.inspect_approved_application(action.package_name)
        )
        return self._result(
            action,
            response={"assessment": assessment.to_dict()},
            error=assessment.error,
            wire_attempted=True,
        )

    @staticmethod
    def _result(
        action: ActionProposal,
        *,
        response: dict[str, Any] | None = None,
        error: str | None = None,
        wire_attempted: bool = False,
    ) -> dict[str, Any]:
        return {
            "request": {
                "action_id": action.action_id,
                "action_type": action.action_type,
                "device_ref": action.device_ref,
                "package_name": action.package_name or None,
            },
            "response": response or {},
            "elapsed_ms": 0.0,
            "error": error,
            "wire_attempted": wire_attempted,
            "blocked_before_wire": not wire_attempted,
        }
