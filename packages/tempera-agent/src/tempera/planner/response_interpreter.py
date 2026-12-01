"""Shared semantic interpretation for normalized planner model responses."""
from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from typing import Any

from tempera.agent.provider import PlannerModelResponse, PlannerToolCall
from tempera.planner.model_events import (
    ActionProposedEvent,
    AssistantTextEvent,
    CompletionEvent,
    EmptyResponseEvent,
    GraphQueryEvent,
    InvalidResponseEvent,
    ModelResponseEvent,
)
from tempera.planner.model_response import normalize_model_response_text
from tempera.state.agent_state import ActionProposal

_ACTION_ARGUMENT_FIELDS: dict[str, frozenset[str]] = {
    "http_request": frozenset(
        {
            "action_type",
            "method",
            "url",
            "reason",
            "risk",
            "may_modify_state",
            "query",
            "headers",
            "body_kind",
            "body",
            "session_ref",
            "planner_referenced_fact_ids",
        }
    ),
    "shell_command": frozenset(
        {
            "action_type",
            "command",
            "container_id",
            "reason",
            "risk",
            "may_modify_state",
            "planner_referenced_fact_ids",
        }
    ),
    "file_write": frozenset(
        {
            "action_type",
            "path",
            "content",
            "reason",
            "risk",
            "may_modify_state",
            "planner_referenced_fact_ids",
        }
    ),
}

_GRAPH_QUERY_FIELDS: dict[str, frozenset[str]] = {
    "graph_overview": frozenset(),
    "node_detail": frozenset({"node_id"}),
    "list_facts": frozenset({"fact_type", "limit"}),
    "trace_path": frozenset({"node_id", "direction", "max_depth"}),
}


class PlannerResponseInterpreter:
    """Convert one provider-neutral response envelope into one semantic event."""

    def __init__(
        self,
        *,
        allowed_action_types: Sequence[str],
        action_tool_types: Mapping[str, str],
        completion_tool_name: str = "finish_planning",
    ) -> None:
        self.allowed_action_types = tuple(allowed_action_types)
        self.action_tool_types = dict(action_tool_types)
        self.completion_tool_name = completion_tool_name

    def interpret(self, response: PlannerModelResponse) -> ModelResponseEvent:
        """Interpret without provider-specific branches or runtime side effects."""
        if response.tool_calls:
            return self._interpret_tool_calls(response.tool_calls)
        return self._interpret_content(response.content)

    def _interpret_tool_calls(
        self, tool_calls: tuple[PlannerToolCall, ...]
    ) -> ModelResponseEvent:
        if len(tool_calls) != 1:
            return InvalidResponseEvent(
                "LLM 응답에는 tool call이 정확히 하나만 있어야 합니다."
            )
        tool_call = tool_calls[0]
        try:
            arguments = self._object_arguments(tool_call.arguments)
            if tool_call.name == self.completion_tool_name:
                unknown = set(arguments) - {"reason"}
                if unknown:
                    raise ValueError(
                        "completion tool에 허용되지 않은 argument가 있습니다."
                    )
                reason = arguments.get("reason")
                if reason is not None and not isinstance(reason, str):
                    raise TypeError("completion reason은 문자열이어야 합니다.")
                return CompletionEvent(reason=reason)

            if tool_call.name in _GRAPH_QUERY_FIELDS:
                return GraphQueryEvent(
                    query_name=tool_call.name,
                    arguments=self._validated_graph_query(
                        tool_call.name,
                        arguments,
                    ),
                )

            action_type = self.action_tool_types.get(tool_call.name)
            if action_type is None or action_type not in self.allowed_action_types:
                raise ValueError(f"허용되지 않은 planner tool입니다: {tool_call.name!r}")
            payload = dict(arguments)
            allowed_fields = _ACTION_ARGUMENT_FIELDS.get(action_type)
            if allowed_fields is not None and set(payload) - allowed_fields:
                raise ValueError("planner tool에 허용되지 않은 argument가 있습니다.")
            provided_action_type = payload.get("action_type")
            if provided_action_type is not None and provided_action_type != action_type:
                raise ValueError("tool 이름과 action_type이 일치하지 않습니다.")
            planner_referenced_fact_ids = self._planner_referenced_fact_ids(
                payload.pop("planner_referenced_fact_ids", [])
            )
            payload["action_type"] = action_type
            return ActionProposedEvent(
                ActionProposal.from_dict(payload),
                planner_referenced_fact_ids=planner_referenced_fact_ids,
            )
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            return InvalidResponseEvent(f"{type(exc).__name__}: {exc}")

    def _interpret_content(self, raw_content: str) -> ModelResponseEvent:
        normalized = normalize_model_response_text(raw_content)
        if not normalized:
            return EmptyResponseEvent()

        try:
            value: Any = json.loads(normalized)
        except json.JSONDecodeError:
            if self._looks_like_structured_intent(normalized):
                return InvalidResponseEvent(
                    "LLM 응답의 structured output이 완전한 JSON object가 아닙니다."
                )
            return self._assistant_text_event(raw_content, normalized)

        if value is None:
            return CompletionEvent()
        if not isinstance(value, dict):
            return InvalidResponseEvent(
                "LLM 응답은 JSON object, completion, 또는 일반 text여야 합니다."
            )
        if not value:
            return CompletionEvent()
        try:
            action = ActionProposal.from_dict(value)
            if action.action_type not in self.allowed_action_types:
                raise ValueError(
                    "Planner Action Space에 허용되지 않은 action_type입니다: "
                    f"{action.action_type!r}"
                )
            return ActionProposedEvent(action)
        except (TypeError, ValueError) as exc:
            return InvalidResponseEvent(f"{type(exc).__name__}: {exc}")

    @staticmethod
    def _object_arguments(arguments: Any) -> dict[str, Any]:
        if isinstance(arguments, str):
            arguments = json.loads(arguments)
        if not isinstance(arguments, dict):
            raise TypeError("LLM tool arguments는 JSON object여야 합니다.")
        return arguments

    @staticmethod
    def _planner_referenced_fact_ids(value: Any) -> tuple[str, ...]:
        if not isinstance(value, list):
            raise TypeError("planner_referenced_fact_ids는 문자열 배열이어야 합니다.")
        if len(value) > 20:
            raise ValueError("planner_referenced_fact_ids는 최대 20개입니다.")
        if any(
            not isinstance(fact_id, str) or not fact_id or len(fact_id) > 128
            for fact_id in value
        ):
            raise ValueError("planner_referenced_fact_ids의 ID 형식이 올바르지 않습니다.")
        if len(set(value)) != len(value):
            raise ValueError("planner_referenced_fact_ids에는 중복 ID를 넣을 수 없습니다.")
        return tuple(value)

    @staticmethod
    def _validated_graph_query(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        allowed = _GRAPH_QUERY_FIELDS[name]
        if set(arguments) - allowed:
            raise ValueError("graph query tool에 허용되지 않은 argument가 있습니다.")
        if name in {"node_detail", "trace_path"}:
            node_id = arguments.get("node_id")
            if not isinstance(node_id, str) or not node_id or len(node_id) > 128:
                raise ValueError("node_id는 1~128자의 문자열이어야 합니다.")
        if name == "list_facts":
            fact_type = arguments.get("fact_type")
            if fact_type is not None and (
                not isinstance(fact_type, str) or not fact_type or len(fact_type) > 128
            ):
                raise ValueError("fact_type은 1~128자의 문자열이어야 합니다.")
            limit = arguments.get("limit", 20)
            if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 50:
                raise ValueError("limit은 1~50의 정수여야 합니다.")
        if name == "trace_path":
            direction = arguments.get("direction", "both")
            if direction not in {"incoming", "outgoing", "both"}:
                raise ValueError("direction 값이 올바르지 않습니다.")
            max_depth = arguments.get("max_depth", 2)
            if (
                isinstance(max_depth, bool)
                or not isinstance(max_depth, int)
                or not 1 <= max_depth <= 5
            ):
                raise ValueError("max_depth는 1~5의 정수여야 합니다.")
        return dict(arguments)

    @staticmethod
    def _looks_like_structured_intent(text: str) -> bool:
        stripped = text.lstrip()
        return stripped.startswith("{")

    @staticmethod
    def _assistant_text_event(
        raw_content: str, normalized: str
    ) -> AssistantTextEvent:
        return AssistantTextEvent(
            text=normalized,
            original_length=len(raw_content),
            response_sha256=hashlib.sha256(raw_content.encode("utf-8")).hexdigest(),
        )
