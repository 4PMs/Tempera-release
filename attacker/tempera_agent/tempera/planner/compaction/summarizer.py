"""Bounded LLM summarization for old Planner context records."""
from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import requests

from tempera.evidence.redaction import redact, redact_text
from tempera.agent.provider import PlannerProvider, PlannerProviderError
from tempera.planner.model_response import normalize_model_response_text

SUMMARY_SYSTEM_PROMPT = """너는 Tempera-Agent context compaction summarizer다.
입력으로 제공된 과거 기록만 요약하고 새로운 사실을 만들지 마라.
evidence/action identifier는 입력에 존재하는 값을 글자 그대로 보존하라.
JSON 밖의 설명이나 Markdown code fence를 출력하지 마라.
반드시 confirmed_facts, completed_areas, unresolved 배열을 가진 JSON object를 반환하라.
confirmed_facts와 unresolved의 각 항목은 summary, evidence_refs, action_ids를 포함해야 한다.
"""


class ContextSummarizerError(ValueError):
    """The summary model returned an unusable compaction result."""


@dataclass(frozen=True)
class ContextSummaryItem:
    summary: str
    evidence_refs: tuple[str, ...] = ()
    action_ids: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "summary": self.summary,
            "evidence_refs": list(self.evidence_refs),
            "action_ids": list(self.action_ids),
        }


@dataclass(frozen=True)
class ContextSummary:
    confirmed_facts: tuple[ContextSummaryItem, ...] = ()
    completed_areas: tuple[str, ...] = ()
    unresolved: tuple[ContextSummaryItem, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "confirmed_facts": [item.to_dict() for item in self.confirmed_facts],
            "completed_areas": list(self.completed_areas),
            "unresolved": [item.to_dict() for item in self.unresolved],
        }


class ContextSummarizer:
    """Summarize old records once without mutating the source AgentState."""

    def __init__(
        self,
        provider: PlannerProvider,
        *,
        max_output_tokens: int = 1500,
        max_input_chars: int = 100_000,
    ):
        if isinstance(max_output_tokens, bool) or not isinstance(max_output_tokens, int):
            raise TypeError("max_output_tokens는 양의 정수여야 합니다.")
        if max_output_tokens <= 0:
            raise ValueError("max_output_tokens는 양의 정수여야 합니다.")
        if isinstance(max_input_chars, bool) or not isinstance(max_input_chars, int):
            raise TypeError("max_input_chars는 양의 정수여야 합니다.")
        if max_input_chars <= 0:
            raise ValueError("max_input_chars는 양의 정수여야 합니다.")
        self.provider = provider
        self.max_output_tokens = max_output_tokens
        self.max_input_chars = max_input_chars

    def summarize(
        self,
        records: Sequence[Mapping[str, Any]],
        *,
        known_secrets: Sequence[str] = (),
    ) -> ContextSummary:
        if not records:
            return ContextSummary()
        source_records = [dict(record) for record in records]
        safe_records = redact(source_records, known_secrets=known_secrets)
        user_prompt = json.dumps(
            {"records": safe_records},
            ensure_ascii=False,
            separators=(",", ":"),
        )
        if len(user_prompt) > self.max_input_chars:
            raise ContextSummarizerError(
                "context summary 입력이 설정된 입력 상한을 초과했습니다."
            )
        try:
            response = self.provider.generate(
                system_prompt=SUMMARY_SYSTEM_PROMPT,
                user_prompt=user_prompt,
                max_tokens=self.max_output_tokens,
                thinking=False,
            )
        except (PlannerProviderError, requests.RequestException) as exc:
            raise ContextSummarizerError(
                "context summary provider 호출에 실패했습니다."
            ) from exc
        if (response.finish_reason or "").strip().lower() in {
            "length",
            "max_tokens",
            "max_token",
        }:
            raise ContextSummarizerError(
                "context summary 응답이 출력 token 상한에서 잘렸습니다."
            )
        summary = _parse_summary(redact_text(response.content, known_secrets))
        _validate_source_identifiers(summary, source_records)
        return summary


def _parse_summary(raw_text: str) -> ContextSummary:
    try:
        data = json.loads(normalize_model_response_text(raw_text))
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        raise ContextSummarizerError("context summary 응답이 유효한 JSON이 아닙니다.") from exc
    if not isinstance(data, dict):
        raise ContextSummarizerError("context summary 응답은 JSON object여야 합니다.")
    return ContextSummary(
        confirmed_facts=_parse_items(data.get("confirmed_facts")),
        completed_areas=_parse_strings(data.get("completed_areas"), "completed_areas"),
        unresolved=_parse_items(data.get("unresolved")),
    )


def _parse_items(value: Any) -> tuple[ContextSummaryItem, ...]:
    if not isinstance(value, list):
        raise ContextSummarizerError("summary item collection은 JSON array여야 합니다.")
    items = []
    for raw_item in value:
        if not isinstance(raw_item, dict):
            raise ContextSummarizerError("summary item은 JSON object여야 합니다.")
        summary = raw_item.get("summary")
        if not isinstance(summary, str) or not summary.strip():
            raise ContextSummarizerError("summary item의 summary는 비어 있지 않은 문자열이어야 합니다.")
        items.append(
            ContextSummaryItem(
                summary=summary.strip(),
                evidence_refs=_parse_strings(raw_item.get("evidence_refs"), "evidence_refs"),
                action_ids=_parse_strings(raw_item.get("action_ids"), "action_ids"),
            )
        )
    return tuple(items)


def _parse_strings(value: Any, field_name: str) -> tuple[str, ...]:
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise ContextSummarizerError(f"{field_name}는 문자열 JSON array여야 합니다.")
    return tuple(item for item in value if item)


def _validate_source_identifiers(
    summary: ContextSummary, records: Sequence[Mapping[str, Any]]
) -> None:
    evidence_refs, action_ids = _collect_source_identifiers(records)
    for item in (*summary.confirmed_facts, *summary.unresolved):
        unknown_evidence = set(item.evidence_refs) - evidence_refs
        unknown_actions = set(item.action_ids) - action_ids
        if unknown_evidence or unknown_actions:
            raise ContextSummarizerError(
                "context summary가 입력에 없는 identifier를 참조했습니다."
            )


def _collect_source_identifiers(
    value: Any,
) -> tuple[set[str], set[str]]:
    evidence_refs: set[str] = set()
    action_ids: set[str] = set()

    def visit(current: Any, field_name: str | None = None) -> None:
        if isinstance(current, Mapping):
            for key, child in current.items():
                visit(child, str(key))
            return
        if isinstance(current, (list, tuple)):
            for child in current:
                visit(child, field_name)
            return
        if not isinstance(current, str):
            return
        if field_name in {"event_id", "evidence_event_id", "evidence_ref", "evidence_refs"}:
            evidence_refs.add(current)
        elif field_name in {"action_id", "action_ids"}:
            action_ids.add(current)

    visit(value)
    return evidence_refs, action_ids
