"""Review approved imported evidence without constructing a target or a runtime."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from tempera.assessment.lifecycle import OperationLifecycle
from tempera.evidence.imported_store import ImportedEvidenceStore
from tempera.state.operation import OperationPlan


@dataclass(frozen=True)
class ReviewOutcome:
    reason: str
    report: Path


def review_imports(
    directory: Path,
    *,
    plan: OperationPlan,
    store: ImportedEvidenceStore,
    cancelled: Callable[[], bool] | None = None,
) -> ReviewOutcome:
    """Verify metadata for the pinned citations; never run an imported artifact.

    An already closed operation only republishes its committed report. A failed
    review is terminal, not a successful empty assessment. Retry a verification
    under a new operation; use the old directory to recover its original report.
    """
    if plan.to_dict()["http_reads"]:
        raise ValueError("file-only review does not accept approved HTTP reads")
    lifecycle = OperationLifecycle(directory, plan)

    def stop_reason() -> str | None:
        if cancelled is not None and cancelled():
            return "cancelled"
        if plan.deadline_at is not None and datetime.now(UTC) >= plan.deadline_at:
            return "deadline_exceeded"
        return None

    outcome = lifecycle.execute(store=store, stop=stop_reason, propagate=False)
    return ReviewOutcome(outcome.reason, outcome.report)
