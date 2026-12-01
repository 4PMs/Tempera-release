"""How far a finished Agent Run got, and why it stopped, read from its own report.

Two different things are kept apart on purpose:

* **Lifecycle:** how the Run ended (it finished its work, reached its step limit, timed out, failed).
* **Customer goal:** whether the objective was shown to be reached. A Run that stopped at its step limit with the goal still open
  has *not* reached it, however many requests it made. Nothing here ever says "reached"; that is the customer's goal to confirm.

Only recorded facts are reported. What the Agent did not record stays unknown (``None``), never zero.
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

from console.backend.runs import agent_history

LIFECYCLE = {"done": "finished", "step_limit": "step_limit", "waiting": "idle", "timeout": "timeout", "failed": "failed"}


def read(root: Path) -> dict[str, Any] | None:
    native = agent_history.report(root)
    if native is None:
        return None
    report = agent_history.read_object(root / "report.json")
    status = report.get("status") if isinstance(report.get("status"), str) else None
    actions = [a for a in native["actions"] if isinstance(a, dict)]
    by_status = Counter(str(a.get("status")) for a in actions)
    open_goals = report.get("open_goals") if isinstance(report.get("open_goals"), list) else None
    counts = report.get("intent_counts") if isinstance(report.get("intent_counts"), dict) else None
    not_checked = {
        "open_goals": len(open_goals) if open_goals is not None else None,
        "open_work": counts.get("open") if counts else None,
        "blocked_work": counts.get("blocked") if counts else None,
    }
    lifecycle = LIFECYCLE.get(status or "", "unknown")
    limitations = []
    if lifecycle == "step_limit":
        limitations.append(f"The Run stopped at its step limit after {len(actions)} action(s); it did not run to completion.")
    elif lifecycle == "idle":
        limitations.append("The planner had nothing more to propose and no work was open, so the Run ended without proving its "
                           "objective. A new instruction can resume it.")
    elif lifecycle == "timeout":
        limitations.append("The Run stopped because its time limit ran out.")
    elif lifecycle == "failed":
        limitations.append("The Run failed before finishing.")
    if not_checked["open_goals"]:
        limitations.append(f"{not_checked['open_goals']} objective(s) were still open: the customer goal was not shown to be reached.")
    unchecked = [n for n in (not_checked["open_work"], not_checked["blocked_work"]) if n]
    if unchecked:
        limitations.append(f"{sum(unchecked)} planned work item(s) were not completed (open or blocked) and were not checked.")
    failed_filter = by_status.get("filter_failed", 0)
    if failed_filter:
        limitations.append(f"{failed_filter} response(s) could not be safely filtered and were discarded unread.")
    return {
        "lifecycle": lifecycle,
        "termination_reason": status if lifecycle in ("step_limit", "idle", "timeout", "failed") else None,
        "goal": {"reached": None, "basis": "not evaluated by the Agent report; a finished or stopped Run is not a reached goal"},
        "actions": {"total": len(actions), "by_status": dict(by_status)},
        "not_checked": not_checked,
        "limitations": limitations,
    }
