"""Objective coverage ledger and resource leases, stored in the TaskStore database.

These helpers run inside a TaskStore transaction and own no connection of their own. An objective is
a customer goal: its open/met state stays on the goal node, and this module only adds what the goal
node cannot hold (approved scope, required coverage, completion conditions, which intent covered
which item with which evidence). Finishing one intent is therefore never the same as meeting an
objective.
"""
from __future__ import annotations

import json


def _json(value, fallback):
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return fallback


def normalize_objective_specs(goals: list[str], specs) -> list[dict]:
    """One normalized spec per goal; `specs` may be shorter or absent."""
    specs = list(specs or ())
    result = []
    for index, goal in enumerate(goals):
        spec = specs[index] if index < len(specs) and isinstance(specs[index], dict) else {}
        coverage = spec.get("coverage") or ()
        scope = spec.get("asset_scope") or ()
        conditions = spec.get("completion_conditions") or ()
        for name, values in (("coverage", coverage), ("asset_scope", scope), ("completion_conditions", conditions)):
            if (not isinstance(values, (list, tuple))
                    or any(not isinstance(item, str) or not item.strip() for item in values)):
                raise ValueError(f"objective {name} must be a list of nonempty strings")
        coverage = tuple(item.strip() for item in coverage)
        if len(set(coverage)) != len(coverage):
            raise ValueError("objective coverage items must be distinct")
        result.append({"coverage": coverage, "asset_scope": tuple(item.strip() for item in scope),
                       "completion_conditions": tuple(item.strip() for item in conditions)})
    return result


def create_objectives(db, task_id: int, goal_nodes: list[tuple[int, str]], specs: list[dict]) -> None:
    for number, ((node_id, _text), spec) in enumerate(zip(goal_nodes, specs), 1):
        db.execute(
            "INSERT INTO objectives(node_id,objective_id,asset_scope,completion_conditions) VALUES(?,?,?,?)",
            (node_id, f"obj-{task_id}-{number}", json.dumps(spec["asset_scope"], ensure_ascii=False),
             json.dumps(spec["completion_conditions"], ensure_ascii=False)))
        for item in spec["coverage"]:
            db.execute("INSERT INTO objective_coverage(node_id,item) VALUES(?,?)", (node_id, item))


def objective_rows(db, exploration: int) -> list[dict]:
    """Every objective of a task with coverage, gaps and the intents/evidence behind them."""
    rows = db.execute(
        "SELECT o.*, n.state AS goal_state, n.text AS text FROM objectives o JOIN nodes n ON n.id=o.node_id "
        "WHERE n.exploration_id=? ORDER BY o.node_id", (exploration,)).fetchall()
    result = []
    for row in rows:
        coverage = [{
            "item": item["item"], "state": item["state"],
            "intent_id": item["intent_id"], "evidence_refs": _json(item["evidence_refs"], []),
        } for item in db.execute(
            "SELECT c.item, c.state, c.evidence_refs, k.intent_id AS intent_id FROM objective_coverage c "
            "LEFT JOIN intent_contracts k ON k.node_id=c.intent_node_id WHERE c.node_id=? ORDER BY c.rowid",
            (row["node_id"],))]
        gaps = [item["item"] for item in coverage if item["state"] != "covered"]
        intent_rows = [{"intent_id": r[0], "state": r[1]} for r in db.execute(
            "SELECT k.intent_id,n.state FROM intent_contracts k JOIN nodes n ON n.id=k.node_id "
            "WHERE n.exploration_id=? AND k.objective_id=? ORDER BY k.node_id", (exploration, row["objective_id"]))]
        intents = [item["intent_id"] for item in intent_rows]
        evidence = sorted({ref for item in coverage for ref in item["evidence_refs"]})
        if row["goal_state"] == "met":
            status = "met"
        elif row["goal_state"] != "open":
            status = row["goal_state"]
        elif coverage and not gaps:
            status = "covered"            # every required item is covered; completion conditions still decide
        elif coverage and len(gaps) < len(coverage):
            status = "partially_covered"
        else:
            status = "in_progress" if intents else "open"
        result.append({
            "objective_id": row["objective_id"], "goal_id": row["node_id"], "text": row["text"],
            "state": row["goal_state"], "status": status,
            "assessment_state": assessment_state(node_state=row["goal_state"], coverage=coverage,
                                                   intents=intent_rows),
            "asset_scope": _json(row["asset_scope"], []),
            "completion_conditions": _json(row["completion_conditions"], []),
            "coverage": coverage, "gaps": gaps, "intents": intents, "evidence_refs": evidence,
            "coverage_states": {name: sum(1 for item in coverage if item["state"] == name) for name in ITEM_STATES
                                if any(item["state"] == name for item in coverage)},
        })
    return result


def resolve_objective(db, exploration: int, payload: dict) -> dict:
    """Admission of an intent's objective link; returns the payload with objective_id settled."""
    rows = db.execute(
        "SELECT o.node_id, o.objective_id FROM objectives o JOIN nodes n ON n.id=o.node_id "
        "WHERE n.exploration_id=? ORDER BY o.node_id", (exploration,)).fetchall()
    objective_id = payload.get("objective_id")
    covers = tuple(payload.get("covers") or ())
    if objective_id is None:
        if len(rows) == 1:
            objective_id = rows[0]["objective_id"]       # only one customer goal: the link is unambiguous
        elif covers:
            raise ValueError("intent covers coverage items but names no objective_id")
    if objective_id is None:
        return payload
    match = next((row for row in rows if row["objective_id"] == objective_id), None)
    if match is None:
        raise ValueError(f"unknown objective_id: {objective_id}")
    known = {r[0] for r in db.execute("SELECT item FROM objective_coverage WHERE node_id=?", (match["node_id"],))}
    # A Planner can copy a Coverage label from another objective while
    # proposing an otherwise valid in-scope intent. Do not abort the whole Run
    # for that metadata error: retain only Coverage items owned by this
    # objective, while the HTTP observation itself remains executable and
    # reportable. Uncredited items stay open and therefore cannot satisfy an
    # exhaustive objective accidentally.
    valid_covers = tuple(item for item in covers if item in known)
    return {**payload, "objective_id": objective_id, "covers": valid_covers}


# Where an item stands. Only `covered` counts toward an objective; the others say honestly why it does not:
#   open       nothing has been tried for it
#   attempted  an intent for it ran but did not look at the target, or did not meet its conditions
#   blocked    the Run's own policy (scope, RoE, approval) stopped it
#   failed     the request or the worker failed
#   covered    an intent for it was verified AND looked at the target (a live, answered request)
#   observed   the target was looked at (a live, answered request) but nothing judged whether that inspected the item; it does not
#              count toward the objective, because an index page answers every request the same way
ITEM_STATES = ("open", "attempted", "blocked", "failed", "observed", "covered")

# Product-facing assessment states are intentionally separate from the small
# node lifecycle vocabulary (open/met/abandoned).  An Objective can be partly
# assessed while it is still operationally open, and a completed Intent is not
# evidence that either one is met.
ASSESSMENT_STATES = ("pending", "in_progress", "met", "partially_met", "unmet", "inconclusive", "policy_limited")


def assessment_state(*, node_state: str, coverage: list[dict], intents=()) -> str:
    """Classify the customer outcome without promoting execution to success.

    ``unmet`` is an explicit abandonment.  Lack of a vulnerability or enough
    evidence remains ``inconclusive``/``in_progress`` rather than a failure.
    """
    if node_state == "met":
        return "met"
    if node_state == "abandoned":
        return "unmet"
    states = {item.get("state") for item in coverage}
    if "covered" in states:
        return "partially_met"
    if "blocked" in states:
        return "policy_limited"
    if states & {"attempted", "observed", "failed"}:
        return "in_progress"
    if any(item.get("state") in {"running", "done", "blocked", "exhausted"} for item in intents):
        return "in_progress"
    return "pending"


def attempt_state(state: str, reason: str | None, outcomes=()) -> str | None:
    """The item state a settled-but-not-covering intent leaves behind; None when it says nothing (a stop)."""
    if state == "stopped":
        return None
    seen = set(outcomes or ())
    if seen & {"policy_blocked", "policy_restricted"}:
        return "blocked"
    if "execution_error" in seen or (reason or "") == "worker_failed":
        return "failed"
    return "attempted"


def record_attempt(db, exploration: int, intent_node: int, state: str, reason: str | None = None, outcomes=()) -> None:
    """An intent covering items ended without covering them: say how, never downgrading an item that is covered."""
    new = attempt_state(state, reason, outcomes)
    contract = db.execute("SELECT objective_id, covers FROM intent_contracts WHERE node_id=?", (intent_node,)).fetchone()
    if new is None or contract is None or not contract["objective_id"]:
        return
    objective = db.execute(
        "SELECT o.node_id FROM objectives o JOIN nodes n ON n.id=o.node_id WHERE n.exploration_id=? AND o.objective_id=?",
        (exploration, contract["objective_id"])).fetchone()
    if objective is None:
        return
    for item in _json(contract["covers"], []):
        db.execute("UPDATE objective_coverage SET state=?,intent_node_id=? WHERE node_id=? AND item=? AND state<>'covered'",
                   (new, intent_node, objective["node_id"], item))


def record_coverage(db, exploration: int, intent_node: int, evidence_refs, *, live_observation: bool = True,
                    credited=None, unjudged: bool = False) -> list[dict]:
    """Mark the items a verified intent covers. Returns objectives whose required coverage became complete.

    `live_observation` is whether the intent looked at the target (an answered request). An intent that only re-read stored data
    is verified for what it did, but it did not inspect anything new, so its items are `attempted`, not `covered`.
    `credited` (optional) is the set of claimed items an independent judge found actually inspected; the others are `attempted`."""
    contract = db.execute("SELECT objective_id, covers FROM intent_contracts WHERE node_id=?", (intent_node,)).fetchone()
    if contract is None or not contract["objective_id"]:
        return []
    covers = _json(contract["covers"], [])
    objective = db.execute(
        "SELECT o.* FROM objectives o JOIN nodes n ON n.id=o.node_id WHERE n.exploration_id=? AND o.objective_id=?",
        (exploration, contract["objective_id"])).fetchone()
    if objective is None or not covers:
        return []
    if not live_observation:
        for item in covers:
            db.execute("UPDATE objective_coverage SET state='attempted',intent_node_id=? WHERE node_id=? AND item=? "
                       "AND state<>'covered'", (intent_node, objective["node_id"], item))
        return []
    if unjudged:
        # No independent judge looked at which items these observations inspected: they are recorded as observed, never covered.
        for item in covers:
            db.execute("UPDATE objective_coverage SET state='observed',intent_node_id=?,evidence_refs=? WHERE node_id=? AND item=? "
                       "AND state NOT IN ('covered')", (intent_node, json.dumps(list(evidence_refs), ensure_ascii=False),
                                                         objective["node_id"], item))
        return []
    if credited is not None:
        for item in [c for c in covers if c not in credited]:
            db.execute("UPDATE objective_coverage SET state='attempted',intent_node_id=? WHERE node_id=? AND item=? "
                       "AND state<>'covered'", (intent_node, objective["node_id"], item))
        covers = [c for c in covers if c in credited]
    for item in covers:
        db.execute(
            "UPDATE objective_coverage SET state='covered',intent_node_id=?,evidence_refs=?,covered_at=CURRENT_TIMESTAMP "
            "WHERE node_id=? AND item=? AND state<>'covered'",
            (intent_node, json.dumps(list(evidence_refs), ensure_ascii=False), objective["node_id"], item))
    open_items = db.execute("SELECT 1 FROM objective_coverage WHERE node_id=? AND state<>'covered' LIMIT 1",
                            (objective["node_id"],)).fetchone()
    return [] if open_items else [dict(objective)]


def has_gaps(db, goal_node: int) -> bool:
    return db.execute("SELECT 1 FROM objective_coverage WHERE node_id=? AND state<>'covered' LIMIT 1",
                      (goal_node,)).fetchone() is not None


def scheduling_index(db, exploration: int) -> dict[str, dict]:
    """objective_id -> {open, gaps} for the scorer."""
    return {row["objective_id"]: {"open": row["status"] in ("open", "in_progress", "partially_covered", "covered"),
                                  "gaps": row["gaps"]}
            for row in objective_rows(db, exploration)}


# ---- resource leases -------------------------------------------------------------------------------------------

def lease_conflict(db, task_id: int, resources, node_id: int) -> tuple[str, str] | None:
    """(resource, holder description) when another intent holds one of the resources, else None."""
    for resource in resources:
        held = db.execute(
            "SELECT l.node_id, l.state, k.intent_id FROM resource_leases l "
            "LEFT JOIN intent_contracts k ON k.node_id=l.node_id WHERE l.task_id=? AND l.resource=?",
            (task_id, resource)).fetchone()
        if held is not None and held["node_id"] != node_id:
            return resource, f"{held['intent_id'] or held['node_id']}:{held['state']}"
    return None


def acquire_leases(db, task_id: int, resources, node_id: int, owner: str) -> None:
    for resource in resources:
        db.execute("INSERT OR IGNORE INTO resource_leases(task_id,resource,node_id,owner) VALUES(?,?,?,?)",
                   (task_id, resource, node_id, owner))


def release_leases(db, task_id: int, node_id: int, *, settled: bool | None = None) -> dict:
    """Release an intent's leases, unless one of its actions may still be in doubt.

    An action that is still `reserved` was started and never recorded as finished, so whether the
    external effect happened is unknown. Releasing then could let a conflicting intent run against a
    half-changed shared resource, so those leases become `unknown` and stay until an operator or the
    deadline settlement resolves them. `settled=True` is for callers that already cancelled the doubt.
    """
    doubtful = False if settled else db.execute(
        "SELECT 1 FROM action_attempts WHERE task_id=? AND intent_id=? AND status='reserved' LIMIT 1",
        (task_id, node_id)).fetchone() is not None
    if doubtful:
        count = db.execute("UPDATE resource_leases SET state='unknown' WHERE task_id=? AND node_id=?",
                           (task_id, node_id)).rowcount
        return {"released": 0, "unknown": count}
    count = db.execute("DELETE FROM resource_leases WHERE task_id=? AND node_id=?", (task_id, node_id)).rowcount
    return {"released": count, "unknown": 0}


def lease_rows(db, task_id: int) -> list[dict]:
    return [dict(row) for row in db.execute(
        "SELECT l.resource, l.state, l.owner, l.acquired_at, k.intent_id FROM resource_leases l "
        "LEFT JOIN intent_contracts k ON k.node_id=l.node_id WHERE l.task_id=? ORDER BY l.resource", (task_id,))]
