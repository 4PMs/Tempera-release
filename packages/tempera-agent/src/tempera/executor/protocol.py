"""Structural contracts for action-type-specific executors."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from tempera.state.agent_state import ActionProposal


class ExecutionResultProtocol(Protocol):
    """Minimum result surface required by runtime/evidence accounting."""

    error: str | None
    wire_attempted: bool


class TypedExecutor(Protocol):
    """Executor that accepts one validated typed action."""

    def _bind_transport_authority(self, token: object) -> None: ...

    def execute(
        self,
        action: ActionProposal,
        *,
        authorization: object | None = None,
    ) -> ExecutionResultProtocol | dict[str, Any]: ...


class RouterAuthorizedExecutor:
    """Extension executor invoked only through a router-owned authority adapter."""

    def __init__(self) -> None:
        pass

    def _bind_transport_authority(self, token: object) -> None:
        del token
        raise RuntimeError("extension authority is owned by the router adapter")

    def execute(
        self,
        action: ActionProposal,
        *,
        authorization: object | None = None,
    ) -> ExecutionResultProtocol | dict[str, Any]:
        del action, authorization
        return {
            "request": {},
            "response": {},
            "elapsed_ms": 0.0,
            "error": "validated transport authorization required",
            "wire_attempted": False,
            "blocked_before_wire": True,
        }

    def _execute_authorized(
        self,
        action: ActionProposal,
    ) -> ExecutionResultProtocol | dict[str, Any]:
        raise NotImplementedError


AuthorizationFactory = Callable[[ActionProposal, str | None, object | None], object | None]


@dataclass(frozen=True)
class ExecutorBinding:
    """Immutable router-side binding for one action type."""

    action_type: str
    executor: TypedExecutor
    authorization_factory: AuthorizationFactory


def effect_attempted(result: object) -> bool:
    """Return whether an executor crossed its external effect boundary.

    Missing or malformed attempt metadata fails closed and is not evidence.
    """
    if isinstance(result, dict):
        return result.get("wire_attempted") is True
    if hasattr(result, "wire_attempted"):
        return result.wire_attempted is True
    return False
