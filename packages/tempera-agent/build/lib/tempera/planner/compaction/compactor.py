"""Stateful projection orchestration for Planner context compaction."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from tempera.planner.compaction.summarizer import (
    ContextSummarizer,
    ContextSummarizerError,
    ContextSummary,
)

COMPACTABLE_FIELDS = (
    "attempted_actions",
    "skipped_actions",
    "rejected_actions",
    "evidence_refs",
    "discovered_hints",
)


class ContextCompactionError(RuntimeError):
    """Context projection could not be refreshed with a valid summary."""


@dataclass(frozen=True)
class ContextCompactionConfig:
    enabled: bool = True
    trigger_chars: int = 40_000
    keep_recent: int = 5
    batch_size: int = 10

    def __post_init__(self) -> None:
        if not isinstance(self.enabled, bool):
            raise TypeError("context compaction enabled는 boolean이어야 합니다.")
        for name, value, minimum in (
            ("trigger_chars", self.trigger_chars, 1),
            ("keep_recent", self.keep_recent, 0),
            ("batch_size", self.batch_size, 1),
        ):
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"context compaction {name}는 정수여야 합니다.")
            if value < minimum:
                raise ValueError(
                    f"context compaction {name}는 {minimum} 이상이어야 합니다."
                )


@dataclass(frozen=True)
class CompactedPlannerContext:
    summary: ContextSummary
    attempted_actions: list[Any]
    skipped_actions: list[Any]
    rejected_actions: list[Any]
    evidence_refs: list[Any]
    discovered_hints: list[Any]


@dataclass
class PlannerContextCompactor:
    config: ContextCompactionConfig = field(default_factory=ContextCompactionConfig)
    _summary: ContextSummary | None = field(default=None, init=False)
    _covered_counts: dict[str, int] = field(
        default_factory=lambda: {field_name: 0 for field_name in COMPACTABLE_FIELDS},
        init=False,
    )

    def project(
        self,
        state_dict: dict[str, Any],
        *,
        raw_prompt_chars: int,
        summarizer: ContextSummarizer,
        known_secrets: tuple[str, ...] = (),
    ) -> CompactedPlannerContext | None:
        """Return a compact projection while retaining source state unchanged."""
        if not self.config.enabled:
            return None

        candidates, next_counts = self._collect_candidates(state_dict)
        should_summarize = (
            self._summary is None and raw_prompt_chars >= self.config.trigger_chars
        ) or (
            self._summary is not None and len(candidates) >= self.config.batch_size
        )

        if should_summarize and candidates:
            records = list(candidates)
            if self._summary is not None:
                records.insert(
                    0,
                    {
                        "kind": "previous_context_summary",
                        "value": self._summary.to_dict(),
                    },
                )
            try:
                updated_summary = summarizer.summarize(
                    records,
                    known_secrets=known_secrets,
                )
            except ContextSummarizerError as exc:
                raise ContextCompactionError(
                    "context summary를 갱신하지 못했습니다."
                ) from exc
            self._summary = updated_summary
            self._covered_counts = next_counts

        return self.current_projection(state_dict)

    def current_projection(
        self, state_dict: dict[str, Any]
    ) -> CompactedPlannerContext | None:
        """Project the last valid summary with the current unsummarized tail."""
        if self._summary is None:
            return None
        return CompactedPlannerContext(
            summary=self._summary,
            attempted_actions=self._remaining(state_dict, "attempted_actions"),
            skipped_actions=self._remaining(state_dict, "skipped_actions"),
            rejected_actions=self._remaining(state_dict, "rejected_actions"),
            evidence_refs=self._remaining(state_dict, "evidence_refs"),
            discovered_hints=self._remaining(state_dict, "discovered_hints"),
        )

    def _collect_candidates(
        self, state_dict: dict[str, Any]
    ) -> tuple[list[dict[str, Any]], dict[str, int]]:
        records: list[dict[str, Any]] = []
        next_counts = dict(self._covered_counts)
        remaining_capacity = self.config.batch_size
        for field_name in COMPACTABLE_FIELDS:
            values = list(state_dict.get(field_name, []))
            start = min(self._covered_counts[field_name], len(values))
            end = max(start, len(values) - self.config.keep_recent)
            batch_end = min(end, start + remaining_capacity)
            for value in values[start:batch_end]:
                records.append({"kind": field_name, "value": value})
            next_counts[field_name] = batch_end
            remaining_capacity -= batch_end - start
        return records, next_counts

    def _remaining(self, state_dict: dict[str, Any], field_name: str) -> list[Any]:
        values = list(state_dict.get(field_name, []))
        start = min(self._covered_counts[field_name], len(values))
        return values[start:]
