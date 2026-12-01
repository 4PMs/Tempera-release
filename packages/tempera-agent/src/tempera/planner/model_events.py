"""Provider-neutral semantic events produced from planner model responses."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from tempera.state.agent_state import ActionProposal


@dataclass(frozen=True)
class ActionProposedEvent:
    """A validated proposal that may enter the runtime safety pipeline."""

    action: ActionProposal
    planner_referenced_fact_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class GraphQueryEvent:
    """One validated, read-only query against the current run graph."""

    query_name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class AssistantTextEvent:
    """Non-executable model text preserved for bounded continuation."""

    text: str
    original_length: int
    response_sha256: str


@dataclass(frozen=True)
class CompletionEvent:
    """An explicit model request to end planning."""

    reason: str | None = None


@dataclass(frozen=True)
class InvalidResponseEvent:
    """Structured intent that failed the shared response contract."""

    reason: str
    correction_allowed: bool = True


@dataclass(frozen=True)
class EmptyResponseEvent:
    """A response with no semantic content."""

    correction_allowed: bool = True


ModelResponseEvent = (
    ActionProposedEvent
    | GraphQueryEvent
    | AssistantTextEvent
    | CompletionEvent
    | InvalidResponseEvent
    | EmptyResponseEvent
)
