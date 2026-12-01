"""Mission intent lifecycle and event ledger.

The ledger is deliberately independent from planners and executors.  It records
why an intent ran, what it produced, and whether another intent may begin.  The
IntentCoordinator remains responsible for invoking the normal Core safety path.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from graphlib import CycleError, TopologicalSorter
from typing import Any, Iterable


TERMINAL_INTENT_STATUSES = frozenset({
    "completed", "handed_off", "failed", "stalled", "invalid_response", "budget_stopped",
})

DEPENDENCY_SATISFIED_STATUSES = frozenset({"completed", "handed_off"})


@dataclass(frozen=True)
class IntentSpec:
    intent_id: str
    objective: str
    priority: int = 0
    depends_on: tuple[str, ...] = ()
    max_action_steps: int | None = None
    asset_scope: tuple[str, ...] = ()
    methodology_id: str | None = None
    methodology_version: str | None = None
    completion_conditions: tuple[str, ...] = ()
    required_evidence: tuple[str, ...] = ()
    roe_snapshot: dict[str, Any] = field(default_factory=dict)
    resource_constraints: tuple[str, ...] = ()
    plan_version: str = "1"


@dataclass
class IntentRecord:
    spec: IntentSpec
    status: str = "pending"
    action_count: int = 0
    model_turns: int = 0
    evidence_event_ids: list[str] = field(default_factory=list)
    # This is intentionally a compact coordination trail, not a second copy of
    # evidence.  OperationPlanners need to know which idea was already exercised, while
    # full request/response material remains in the normal evidence store.
    recent_actions: list[dict[str, Any]] = field(default_factory=list)
    blocked_reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "intent_id": self.spec.intent_id,
            "objective": self.spec.objective,
            "priority": self.spec.priority,
            "depends_on": list(self.spec.depends_on),
            "max_action_steps": self.spec.max_action_steps,
            "asset_scope": list(self.spec.asset_scope),
            "methodology_id": self.spec.methodology_id,
            "methodology_version": self.spec.methodology_version,
            "completion_conditions": list(self.spec.completion_conditions),
            "required_evidence": list(self.spec.required_evidence),
            "roe_snapshot": dict(self.spec.roe_snapshot),
            "resource_constraints": list(self.spec.resource_constraints),
            "plan_version": self.spec.plan_version,
            "status": self.status,
            "action_count": self.action_count,
            "model_turns": self.model_turns,
            "evidence_event_ids": list(self.evidence_event_ids),
            "recent_actions": list(self.recent_actions),
            "blocked_reason": self.blocked_reason,
        }


class IntentTracker:
    """Tracks intent dependencies and records mission decisions.

    A dependency is satisfied only after its intent completes.  Failed or
    stalled dependencies leave their dependents pending with an explicit reason,
    which makes an incomplete mission explainable instead of silently running a
    downstream worker on missing evidence.
    """

    def __init__(self, specs: Iterable[IntentSpec]) -> None:
        specs = tuple(specs)
        ids = {spec.intent_id for spec in specs}
        if len(ids) != len(specs) or any(not isinstance(item, str) or not item.strip() for item in ids):
            raise ValueError("intent IDs must be distinct nonempty strings")
        for spec in specs:
            if len(set(spec.depends_on)) != len(spec.depends_on):
                raise ValueError(f"intent {spec.intent_id!r} has duplicate dependencies")
            unknown = set(spec.depends_on) - ids
            if unknown:
                raise ValueError(f"intent {spec.intent_id!r} has unknown dependencies: {sorted(unknown)}")
            if spec.intent_id in spec.depends_on:
                raise ValueError(f"intent {spec.intent_id!r} cannot depend on itself")
        try:
            TopologicalSorter({spec.intent_id: spec.depends_on for spec in specs}).prepare()
        except CycleError:
            raise ValueError("cyclic intent dependencies") from None
        self.records = {spec.intent_id: IntentRecord(spec) for spec in specs}
        self.events: list[dict[str, Any]] = []

    def _record(self, event_type: str, intent_id: str, **details: Any) -> None:
        self.events.append({"type": event_type, "intent_id": intent_id, **details})

    def ready_ids(self) -> list[str]:
        ready: list[str] = []
        for intent_id, record in self.records.items():
            if record.status != "pending":
                continue
            dependencies = [self.records[dep] for dep in record.spec.depends_on]
            failed = [
                dep.spec.intent_id for dep in dependencies
                if dep.status in TERMINAL_INTENT_STATUSES - DEPENDENCY_SATISFIED_STATUSES
            ]
            if failed:
                record.blocked_reason = f"dependency_not_completed:{','.join(failed)}"
                continue
            if all(dep.status in DEPENDENCY_SATISFIED_STATUSES for dep in dependencies):
                ready.append(intent_id)
        return sorted(ready, key=lambda item: (-self.records[item].spec.priority, item))

    def start(self, intent_id: str) -> None:
        record = self.records[intent_id]
        if record.status != "pending":
            raise ValueError(f"intent {intent_id!r} cannot start from {record.status!r}")
        record.status = "active"
        record.blocked_reason = None
        self._record("intent_started", intent_id)

    def finish(self, intent_id: str, status: str, *, reason: str | None = None) -> None:
        if status not in TERMINAL_INTENT_STATUSES:
            raise ValueError(f"invalid terminal intent status: {status}")
        record = self.records[intent_id]
        record.status = status
        record.blocked_reason = reason
        self._record("intent_finished", intent_id, status=status, reason=reason)

    def record_turn(self, intent_id: str) -> None:
        self.records[intent_id].model_turns += 1

    def record_action(
        self,
        intent_id: str,
        result: dict[str, Any],
        *,
        action_type: str | None = None,
        action_summary: str | None = None,
    ) -> None:
        record = self.records[intent_id]
        record.action_count += 1
        evidence_event_id = result.get("evidence_event_id")
        if isinstance(evidence_event_id, str) and evidence_event_id:
            record.evidence_event_ids.append(evidence_event_id)
        compact_action = {
            "action_type": action_type or "unknown",
            "summary": (action_summary or "").strip()[:600],
            "decision": str(result.get("decision") or "unknown"),
            "evidence_event_id": evidence_event_id,
        }
        record.recent_actions.append(compact_action)
        # Bound the artifact and, more importantly, the cross-worker context.
        if len(record.recent_actions) > 12:
            del record.recent_actions[:-12]
        self._record(
            "action_reviewed", intent_id,
            decision=result.get("decision"), evidence_event_id=evidence_event_id,
            action_type=compact_action["action_type"],
        )

    def coordination_context(self, *, limit: int = 16) -> list[str]:
        """Return bounded, non-evidence coordination facts for OperationPlanner prompts.

        The Core never interprets a hypothesis as true or false here.  It only
        reports that a worker already tried an action and its policy/execution
        outcome, leaving factual interpretation to the planner and Evidence
        Store.  This prevents parallel OperationPlanners from blindly retrying the same
        line of work without adding a benchmark-specific policy to the Core.
        """
        lines: list[str] = []
        for intent_id in sorted(self.records):
            for action in self.records[intent_id].recent_actions:
                summary = action.get("summary") or "(no planner summary)"
                line = (
                    f"Mission coordination: intent={intent_id}; "
                    f"action={action.get('action_type', 'unknown')}; "
                    f"outcome={action.get('decision', 'unknown')}; "
                    f"planner rationale={summary}"
                )
                if line not in lines:
                    lines.append(line)
        return lines[-limit:]

    def snapshot(self) -> list[dict[str, Any]]:
        return [self.records[key].to_dict() for key in sorted(self.records)]
