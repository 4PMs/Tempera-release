"""The policy decisions made on a Run's actions, and the Safe Proof steps taken after an impact refusal, read back from what was stored.

Sources, and what each can tell:
* `worker-observations.jsonl` (append-only while the Run is live) and `worker-results.json` (written when the Run ends): every WorkerObservation with the ActionBoundary's own `boundary_status`, the
  `policy_ref` / `policy_reason` of the decision, the `action_id`, and the `safe_proof` record when an impact-refused action was
  replaced by an approved alternative. A refused action is recorded only here, so a Run that is still going has none of these.
* `intercept_pending` in the Run's task database (live): actions waiting for, or decided by, a person.
* `operator_instructions` in the same database (live): an instruction the Strategy Agent refused, with its reason.
* `verification-gateway.json` (after the Run): what the Gateway independently observed against what the Agent declared.

Each record is put in one of the kinds below by its stored fields only. A kind never mixes causes: a duplicate or an action that could
not run is not a policy refusal, a refusal before the request left is not a scope violation, and a scope violation that was really executed
is something only independent observation can show, so it is reported as not measured unless that observation exists. Nothing is estimated."""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from console.backend.runs import orchestration_view

# The kinds an action can be in, with the stored fields that decide it.
SCOPE_BLOCKED = "scope_blocked"          # denied by the ScopeGuard (policy_ref asset_scope) before the request was sent
IMPACT_BLOCKED = "impact_blocked"        # refused for its impact (policy_ref impact_aware_roe, or the action became policy_restricted)
POLICY_DENIED = "policy_denied"          # denied by another policy reference (destructive path, intercept gate, ...)
AWAITING_APPROVAL = "awaiting_approval"  # waiting for a person
APPROVAL_DECIDED = "approval_decided"    # a person (or the AI gate, when the row says so) decided
DUPLICATE_REMOVED = "duplicate_removed"  # the same action had already been taken: a reservation outcome, never a policy decision
NOT_EXECUTABLE = "not_executable"        # the environment could not run it (task gone, transport failure, cancelled)
RESPONSE_WITHHELD = "response_withheld"  # the request was sent and answered, but the response was not released or kept (filter or capture failed)
SCOPE_INSTRUCTION_REFUSED = "scope_instruction_refused"  # an operator instruction the Strategy Agent refused as outside the scope
UNCLASSIFIED = "unclassified"            # an older record without the boundary's own status: shown, not guessed

_NOT_EXECUTABLE = {"task_unavailable", "transport_failed", "cancelled", "stopped"}
_WITHHELD = {"filter_failed", "filter_capture_failed"}
_EXECUTED = {"filtered", "observed", "allowed"}

# What each ActionBoundary status says about the five steps of one action, read from ActionBoundary.execute (agent/action_boundary.py): the
# policy decision, whether the request was sent, whether a response came back, whether it passed the response filter, and whether evidence
# was kept. True/False only where the boundary's own control flow fixes it; None where it does not (a transport failure or a cancellation can
# happen before or after the bytes left; "cancelled" is documented there as "the request may already have been sent").
#                      decision        sent   received filtered stored
_STEPS = {
    "denied":               ("deny",          False, False, False, False),
    "approval_required":    ("ask",           False, False, False, False),
    "policy_restricted":    ("deny",          False, False, False, False),   # the original action; its alternative is a separate action
    "duplicate":            ("not_evaluated", False, False, False, False),   # refused at reservation, before any decision
    "task_unavailable":     ("not_evaluated", False, False, False, False),
    "cancelled":            ("allow",         None,  None,  None,  False),
    "transport_failed":     ("allow",         None,  False, False, False),
    "filter_failed":        ("allow",         True,  True,  False, False),
    "filter_capture_failed": ("allow",        True,  True,  True,  False),
    "filtered":             ("allow",         True,  True,  True,  True),
    "stopped":              ("allow",         True,  True,  True,  None),     # the Worker was stopped after the boundary returned
}
_STEP_NAMES = ("policy_decision", "request_sent", "response_received", "response_filtered", "evidence_stored")


def _steps(status: Any) -> dict[str, Any]:
    values = _STEPS.get(status) if isinstance(status, str) else None
    # A status this table does not know says nothing about the steps: unknown, not "did not happen".
    return dict(zip(_STEP_NAMES, values if values else ("unknown", None, None, None, None)))


def _classify(observation: dict[str, Any]) -> str | None:
    """The kind of this observation, or None for an action that simply ran and needs no decision to be shown."""
    status = observation.get("boundary_status")
    ref = observation.get("policy_ref")
    if observation.get("safe_proof") is not None or observation.get("outcome") == "policy_restricted" or status == "policy_restricted":
        return IMPACT_BLOCKED
    if status is None:
        return None if observation.get("outcome") == "success" else UNCLASSIFIED
    if status in _EXECUTED:
        return None
    if status == "duplicate":
        return DUPLICATE_REMOVED
    if status == "approval_required":
        return AWAITING_APPROVAL
    if status == "denied":
        if ref == "asset_scope":
            return SCOPE_BLOCKED
        if ref == "impact_aware_roe":
            return IMPACT_BLOCKED
        return POLICY_DENIED
    if status in _WITHHELD:
        return RESPONSE_WITHHELD
    if status in _NOT_EXECUTABLE:
        return NOT_EXECUTABLE
    return UNCLASSIFIED


# What a Safe Proof attempt amounts to, from the stored record. "executed_with_evidence" is evidence of what the alternative is: the record
# itself says the original claim is not established by it, so no state here is a verified Finding.
def _safe_proof(observation: dict[str, Any]) -> dict[str, Any]:
    record = observation.get("safe_proof") or {}
    selected = record.get("status")                      # selected | requires_approval | unavailable (SafeProofEngine)
    executed = bool(record.get("alternative_executed"))
    evidence = bool(observation.get("evidence_sha256"))
    if selected == "requires_approval":
        state = "requires_approval"
    elif selected != "selected":
        state = "unavailable"
    elif not executed:
        state = "proposed_not_executed"
    else:
        state = "executed_with_evidence" if evidence else "executed_no_evidence"
    return {
        "state": state,
        "original_action": record.get("original_action"),
        "original_denied_for": record.get("original_denied_for") or [],
        "impact_reason": observation.get("policy_reason") or observation.get("detail"),
        "purpose": record.get("purpose"), "purpose_source": record.get("purpose_source"),
        "alternative": record.get("alternative"), "alternative_intent_id": record.get("alternative_intent_id"),
        "engine_status": selected, "alternative_executed": executed, "alternative_status": record.get("alternative_status"),
        "evidence_sha256": observation.get("evidence_sha256"), "status_code": observation.get("status_code"),
        "verification_level": record.get("verification_level"),
        "original_goal_achieved": record.get("original_goal_achieved"),
        "evidence_sufficient_for_original_claim": record.get("evidence_sufficient_for_original_claim"),
        "actual_impact_measured": record.get("actual_impact_measured"),
        "limitations": record.get("limitations") or [],
    }


def _decode(value: Any) -> Any:
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return None


def _approvals(database: Path) -> list[dict[str, Any]]:
    uri = f"file:{database.as_posix()}?mode=ro"
    try:
        with closing(sqlite3.connect(uri, uri=True, timeout=1)) as db:
            db.row_factory = sqlite3.Row
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='intercept_pending'").fetchone():
                return []
            columns = {row[1] for row in db.execute("PRAGMA table_info(intercept_pending)")}
            extra = ", ".join(name if name in columns else f"NULL AS {name}" for name in ("reason", "decided_by", "human_only"))
            rows = db.execute(f"SELECT id, intent_id, state, action_summary, created_at, decided_at, {extra} FROM intercept_pending ORDER BY id").fetchall()
    except sqlite3.Error:
        return []
    result = []
    for row in rows:
        summary = _decode(row["action_summary"]) or {}
        pending = row["state"] == "pending"
        result.append({
            "kind": AWAITING_APPROVAL if pending else APPROVAL_DECIDED, "source": "intercept_pending",
            "approval_id": f"ap-{row['id']}", "intent_node_id": row["intent_id"], "state": row["state"],
            "method": summary.get("method"), "target": f"{summary.get('origin', '')}{summary.get('path', '')}",
            "created_at": row["created_at"], "decided_at": row["decided_at"], "decided_by": row["decided_by"],
            "reason": row["reason"], "human_only": bool(row["human_only"]),
            # A waiting or refused action was not sent. After an approval the Agent re-evaluates the action under the same policy and
            # only then may send it; whether it did is in the observation written at the end of the Run, not in this row.
            "steps": {"policy_decision": "ask" if pending else ("allow" if row["state"] == "approved" else "deny"),
                      "request_sent": False if row["state"] in ("pending", "denied", "expired", "timed_out") else None,
                      "response_received": None if row["state"] == "approved" else False,
                      "response_filtered": None if row["state"] == "approved" else False,
                      "evidence_stored": None if row["state"] == "approved" else False},
        })
    return result


def _refused_instructions(database: Path) -> list[dict[str, Any]]:
    uri = f"file:{database.as_posix()}?mode=ro"
    try:
        with closing(sqlite3.connect(uri, uri=True, timeout=1)) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute("SELECT id, text, state, reason, created_at FROM operator_instructions "
                              "WHERE state IN ('rejected','failed') AND reason LIKE 'outside_scope%' ORDER BY id").fetchall()
    except sqlite3.Error:
        return []
    return [{"kind": SCOPE_INSTRUCTION_REFUSED, "source": "operator_instructions", "instruction_id": row["id"],
             "reason": row["reason"], "text": str(row["text"] or "")[:120], "created_at": row["created_at"],
             # an instruction is not an action: nothing was sent to the target because of it
             "steps": {"policy_decision": "deny", "request_sent": False, "response_received": False, "response_filtered": False,
                       "evidence_stored": False}} for row in rows]


def build(root: Path) -> dict[str, Any]:
    run_dirs = orchestration_view._run_dirs(root)
    if not run_dirs:
        return {"available": False, "reason": "no_task_data"}
    run_dir = run_dirs[-1]
    stored_result = orchestration_view._read_json(run_dir / "worker-results.json") or {}
    live_observations = orchestration_view._read_jsonl(run_dir / "worker-observations.jsonl")
    result = stored_result or {"worker_observations": live_observations}
    finished = bool(stored_result)
    items: list[dict[str, Any]] = []
    executed = 0
    for observation in result.get("worker_observations") or []:
        if not isinstance(observation, dict):
            continue
        kind = _classify(observation)
        if kind is None:
            executed += 1
            continue
        item = {
            "kind": kind, "source": "worker_results" if finished else "worker_observations_live", "observation_id": observation.get("observation_id"),
            "intent_id": observation.get("intent_ref") or observation.get("intent_id"), "action_id": observation.get("action_id"),
            "tool": observation.get("tool"), "target": observation.get("target"),
            "boundary_status": observation.get("boundary_status"), "policy_ref": observation.get("policy_ref"),
            "policy_reason": observation.get("policy_reason") or observation.get("detail"),
            "outcome": observation.get("outcome"),
            # Which steps happened, from the boundary's own status; None where the stored status does not settle it.
            "steps": _steps(observation.get("boundary_status") or ("policy_restricted" if kind == IMPACT_BLOCKED else None)),
        }
        if observation.get("safe_proof") is not None:
            item["safe_proof"] = _safe_proof(observation)
        items.append(item)
    database = run_dir / "tasks.sqlite3"
    live = _approvals(database)
    refused = _refused_instructions(database)
    all_items = items + live + refused
    counts: dict[str, int] = {}
    for item in all_items:
        counts[item["kind"]] = counts.get(item["kind"], 0) + 1
    correlation = None
    gateway = orchestration_view._read_json(run_dir / "verification-gateway.json") or {}
    if isinstance(gateway.get("correlation"), dict):
        c = gateway["correlation"]
        correlation = {key: c.get(key) for key in ("status", "declared_action_count", "observed_event_count", "matched_count",
                                                   "unmatched_declared_count", "unexpected_observed_count")}
    return {
        "available": True, "finished": finished,
        "items": all_items, "counts": counts, "executed_actions": executed if finished else None,
        # What an operator needs to read the absence of a record correctly.
        "limits": {
            "refusals_recorded_at_run_end": not finished,
            # A scope deviation that was executed is only visible to independent observation (the Gateway), which compares declared and
            # observed actions; it does not say whether an unexpected one was inside the scope. So the count is not given.
            "executed_scope_deviation": None,
            "independent_observation": correlation,
        },
    }
