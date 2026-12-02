"""Pure coverage lifecycle evaluation used by the persisted objective ledger."""
from __future__ import annotations


class CoverageEvaluator:
    """Derive one display/audit state without owning or mutating storage."""

    _RESTRICTED_REASONS = (
        "roe_blocked", "policy_blocked", "policy_restricted", "approval_required",
    )

    def evaluate(self, canonical_state: str, candidates: list[dict], *,
                 verification_verdict: str | None = None) -> str:
        if canonical_state == "covered":
            return "verified" if verification_verdict == "verified" else "covered"
        states = {item.get("state") for item in candidates}
        if "running" in states:
            return "in_progress"
        if "open" in states:
            return "planned"
        reasons = {str(item.get("status_reason") or "") for item in candidates}
        if any(reason.startswith(self._RESTRICTED_REASONS) for reason in reasons):
            return "restricted"
        if candidates:
            return "inconclusive"
        return "uncovered"


__all__ = ["CoverageEvaluator"]
