"""Progress detection for a run: is the work still producing anything new?

Counted as progress: a newly covered coverage item, a new stored response body, or a newly met goal. A new
action remains in the ledger and can still cover a different asset, but an otherwise identical response does not
reset the stall detector merely because its URL or action signature is new. Repeating an action, retrying under the same conditions, or finishing
an intent that observed nothing new is not. After `stall_rounds` consecutive Worker results without
progress the tracker asks for one limited re-plan; if that also yields nothing for another
`stall_rounds` results it reports a stall, and the run ends as partial or stalled instead of spending
more of the budget. No fixed step count is involved.
"""
from __future__ import annotations

from collections import Counter

from tempera.intents.scheduling import (
    MAX_SEMANTIC_FAILURES, action_signature, semantic_action_signature, vulnerability_class,
)

DEFAULT_STALL_ROUNDS = 4
CAPABILITY_ONLY_STALL_ROUNDS = 16
MAX_REPLANS_PER_STALL = 1
MAX_COVERAGE_ATTEMPTS = 3


def _coverage_attempts(state: dict) -> int:
    """Count bounded, distinct attempts against named coverage without treating every probe as progress forever."""
    attempts: dict[str, set[str]] = {}
    for intent in state.get("intents", ()):
        if intent.get("state") != "done":
            continue
        signature = semantic_action_signature(intent.get("text"))
        if not signature:
            continue
        for item in intent.get("covers") or ():
            if isinstance(item, str) and item:
                attempts.setdefault(item, set()).add(signature)
    return sum(min(MAX_COVERAGE_ATTEMPTS, len(signatures)) for signatures in attempts.values())


def progress_marks(state: dict) -> dict[str, int]:
    """Counters that only move when something genuinely new was learned."""
    return {
        "covered": sum(1 for objective in state.get("objectives", ())
                       for item in objective.get("coverage", ()) if item.get("state") == "covered"),
        # distinct stored response bodies, not number of requests
        "evidence": int(state.get("evidence_count", 0)),
        "coverage_attempts": _coverage_attempts(state),
        "goals_met": sum(1 for goal in state.get("goals", ()) if goal.get("state") == "met"),
    }


def repetition(state: dict) -> dict:
    """Same action attempted more than once, and the same action retried with the same conditions."""
    actions: Counter = Counter()
    conditions: Counter = Counter()
    vulnerability_failures: Counter = Counter()
    for intent in state.get("intents", ()):
        if intent.get("state") not in {"done", "blocked", "exhausted", "stopped"}:
            continue
        signature = action_signature(intent.get("text"))
        if signature is None:
            continue
        actions[signature] += 1
        conditions[(signature, tuple(intent.get("completion_conditions") or ()),
                    tuple(intent.get("covers") or ()))] += 1
        if intent.get("state") in {"blocked", "exhausted", "stopped"}:
            tag = vulnerability_class(intent.get("text"))
            if tag:
                vulnerability_failures[tag] += 1
    return {
        "repeated_actions": sorted(sig for sig, n in actions.items() if n > 1),
        "retried_same_conditions": sorted(sig for (sig, _c, _v), n in conditions.items() if n > 1),
        "vulnerability_class_failures": dict(sorted(vulnerability_failures.items())),
    }


def semantic_failure_counts(state: dict) -> dict[str, int]:
    return repetition(state)["vulnerability_class_failures"]


class ProgressTracker:
    def __init__(self, stall_rounds: int = DEFAULT_STALL_ROUNDS, *, capability_only: bool = False,
                 semantic_failure_limit: int = MAX_SEMANTIC_FAILURES):
        if type(stall_rounds) is not int or stall_rounds < 1:
            raise ValueError("stall_rounds must be a positive integer")
        self.stall_rounds = max(stall_rounds, CAPABILITY_ONLY_STALL_ROUNDS) if capability_only else stall_rounds
        if type(semantic_failure_limit) is not int or semantic_failure_limit < 1:
            raise ValueError("semantic_failure_limit must be a positive integer")
        self.semantic_failure_limit = semantic_failure_limit
        self._marks: dict[str, int] | None = None
        self.idle = 0
        self.replans = 0
        self.ever_progressed = False
        self.events: list[dict] = []
        # The highest intent id when the last re-plan was requested: work planned in answer to the re-plan has a
        # higher id. A stall is declared only after that work had its own chance (see observe).
        self._replan_floor: int | None = None

    def observe(self, state: dict) -> str:
        """One Worker result has settled. Returns 'progress', 'idle', 'replan' or 'stalled'."""
        marks = progress_marks(state)
        previous, self._marks = self._marks, marks
        if previous is None:
            return "progress"      # the first look is only a baseline
        gained = {key: marks[key] - previous[key] for key in marks if marks[key] > previous[key]}
        if gained:
            self.idle, self.replans, self.ever_progressed = 0, 0, True
            self._replan_floor = None
            return "progress"
        semantic_failures = semantic_failure_counts(state)
        exhausted = {tag: count for tag, count in semantic_failures.items()
                     if count >= self.semantic_failure_limit}
        if exhausted and self.replans < MAX_REPLANS_PER_STALL:
            self.replans += 1
            self.idle = 0
            self._replan_floor = max((i["id"] for i in state.get("intents", ()) if isinstance(i.get("id"), int)),
                                     default=0)
            self.events.append({"event": "semantic_replan_requested",
                                "worker_revision": state.get("worker_revision"),
                                "vulnerability_classes": exhausted, **repetition(state)})
            return "replan"
        self.idle += 1
        if self.idle < self.stall_rounds:
            return "idle"
        if self.replans < MAX_REPLANS_PER_STALL:
            self.replans += 1
            self.idle = 0
            self._replan_floor = max((i["id"] for i in state.get("intents", ()) if isinstance(i.get("id"), int)),
                                     default=0)
            self.events.append({"event": "replan_requested", "worker_revision": state.get("worker_revision"),
                                **repetition(state)})
            return "replan"
        if self._replan_floor is not None:
            # Results of work queued before the re-plan must not use up the re-plan's chance: a Run once ended "stalled"
            # with the five intents Strategy proposed in answer to the re-plan still open and never tried. The stall
            # waits while re-planned work is still open and has not yet had `stall_rounds` results of its own; it is
            # declared at once when the re-plan left nothing to run. Bounded either way: one re-plan, its own work.
            after = [i for i in state.get("intents", ())
                     if isinstance(i.get("id"), int) and i["id"] > self._replan_floor]
            settled = sum(1 for i in after if i.get("state") not in ("open", "running"))
            if settled < self.stall_rounds and any(i.get("state") in ("open", "running") for i in after):
                return "idle"
        self.events.append({"event": "stalled", "worker_revision": state.get("worker_revision"),
                            "ever_progressed": self.ever_progressed, **repetition(state)})
        return "stalled"

    def context(self, state: dict) -> dict:
        """What the Strategy Agent is told when a limited re-plan is requested."""
        return {"idle_results": self.stall_rounds, "marks": progress_marks(state), **repetition(state),
                "instruction": "No new coverage or evidence in the last results. Choose a different "
                               "vulnerability class or target path that addresses a remaining coverage gap, "
                               "or propose nothing."}
