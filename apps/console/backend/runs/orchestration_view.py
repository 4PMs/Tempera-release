"""What the Run's scheduler actually did, read back from its stored data.

Sources, in this order of authority: the Run's task database (intent states, owners, dependencies, contracts) and the
`worker-results.json` the Agent wrote (spans, observations, completion judgements, usage, verification, termination).
Nothing is estimated: a field with no stored source is absent or `None`, never a placeholder.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    try:
        with path.open(encoding="utf-8") as stream:
            for line in stream:
                try:
                    value = json.loads(line)
                except ValueError:
                    continue
                if isinstance(value, dict):
                    records.append(value)
    except OSError:
        pass
    return records


def _run_dirs(root: Path) -> list[Path]:
    found = sorted(path.parent for path in (root / "agent" / "runs").glob("*/tasks.sqlite3"))
    if (root / "tasks.sqlite3").is_file():
        found.append(root)
    return found


def _decode(value: Any, fallback: Any) -> Any:
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return fallback


def _stored_intents(database: Path) -> list[dict[str, Any]]:
    uri = f"file:{database.as_posix()}?mode=ro"
    try:
        with closing(sqlite3.connect(uri, uri=True, timeout=1)) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(
                "SELECT n.id, n.state, n.owner, n.status_reason, n.completed_at, n.text, c.intent_id, "
                "c.completion_conditions, c.required_evidence, c.asset_scope, c.methodology_id "
                "FROM nodes n LEFT JOIN intent_contracts c ON c.node_id = n.id "
                "WHERE n.kind='intent' ORDER BY n.id").fetchall()
            dependencies: dict[int, list[int]] = {}
            for edge in db.execute("SELECT source, target FROM edges WHERE relation='depends_on'"):
                dependencies.setdefault(edge["target"], []).append(edge["source"])
            names = {row["id"]: row["intent_id"] or str(row["id"]) for row in rows}
            states = {row["id"]: row["state"] for row in rows}
    except sqlite3.Error:
        return []
    result = []
    for row in rows:
        depends = [names[d] for d in dependencies.get(row["id"], []) if d in names]
        unmet = [names[d] for d in dependencies.get(row["id"], []) if states.get(d) not in ("done", "handed_off")]
        result.append({
            "node_id": row["id"], "intent_id": row["intent_id"] or str(row["id"]), "state": row["state"],
            "worker": row["owner"], "status_reason": row["status_reason"], "completed_at": row["completed_at"],
            "depends_on": depends,
            # An open intent whose predecessors are not done is waiting on them; this is read, not guessed.
            "waiting_on": unmet if row["state"] == "open" else [],
            "completion_conditions": _decode(row["completion_conditions"], []),
            "required_evidence": _decode(row["required_evidence"], []),
            "methodology_id": row["methodology_id"],
            "summary": row["text"],
        })
    return result


def _concluded_objectives(live: list[dict], result: dict) -> list[dict]:
    """Live objectives, with a finished Run's concluded assessment (state and reason) taken from the Agent's result: the
    task database alone cannot tell a Run that ended from one still working, so it is never re-derived here."""
    final = {o.get("objective_id"): o for o in result.get("objectives") or [] if isinstance(o, dict)}
    if not live:
        return list(final.values())
    merged = []
    for objective in live:
        concluded = final.get(objective.get("objective_id"))
        if concluded is not None:
            objective = {**objective, "assessment_state": concluded.get("assessment_state", objective.get("assessment_state")),
                         "assessment_reason": concluded.get("assessment_reason"),
                         "assessment_basis": concluded.get("assessment_basis"),
                         "assessment_limits": concluded.get("assessment_limits", [])}
        merged.append(objective)
    return merged


def _stored_ledger(database: Path) -> dict[str, Any]:
    """Objectives, coverage, resource leases, scheduling decisions and verification reports, read live from the task
    database, so a running Run shows them too. Missing tables (an older Run) simply yield empty lists."""
    uri = f"file:{database.as_posix()}?mode=ro"
    out: dict[str, Any] = {"objectives": [], "resource_leases": [], "scheduling": [], "verification_feedback": []}
    try:
        with closing(sqlite3.connect(uri, uri=True, timeout=1)) as db:
            db.row_factory = sqlite3.Row
            for row in db.execute("SELECT o.node_id, o.objective_id, o.asset_scope, o.completion_conditions, "
                                  "n.state, n.text FROM objectives o JOIN nodes n ON n.id=o.node_id ORDER BY o.node_id"):
                coverage = [{"item": c["item"], "state": c["state"], "evidence_refs": _decode(c["evidence_refs"], []),
                             "intent_id": c["intent_id"]} for c in db.execute(
                    "SELECT c.item, c.state, c.evidence_refs, k.intent_id FROM objective_coverage c "
                    "LEFT JOIN intent_contracts k ON k.node_id=c.intent_node_id WHERE c.node_id=? ORDER BY c.rowid",
                    (row["node_id"],))]
                gaps = [c["item"] for c in coverage if c["state"] != "covered"]
                if row["state"] == "met":
                    status = "met"
                elif row["state"] != "open":
                    status = row["state"]
                elif coverage and not gaps:
                    status = "covered"
                elif coverage and len(gaps) < len(coverage):
                    status = "partially_covered"
                else:
                    status = "open"
                linked =[(r[0], r[1]) for r in db.execute(
                    "SELECT k.intent_id, n.state FROM intent_contracts k JOIN nodes n ON n.id=k.node_id "
                    "WHERE k.objective_id=? ORDER BY k.node_id", (row["objective_id"],))]
                # The same live rule as the Agent's objective_ledger.assessment_state; a finished Run's concluded state
                # (inconclusive / policy_limited and its reason) comes from the Agent's result, see orchestration_view().
                if any(c["state"] in {"attempted", "observed", "failed"} for c in coverage):
                    assessment_state = "in_progress"
                elif any(state in {"running", "done", "blocked", "exhausted"} for _, state in linked):
                    assessment_state = "in_progress"
                else:
                    assessment_state = "pending"
                if row["state"] == "met":
                    assessment_state = "met"
                elif row["state"] == "abandoned":
                    assessment_state = "unmet"
                elif any(c["state"] == "covered" for c in coverage):
                    assessment_state = "partially_met"
                elif any(c["state"] == "blocked" for c in coverage):
                    assessment_state = "policy_limited"
                out["objectives"].append({
                    "objective_id": row["objective_id"], "text": row["text"], "status": status,
                    "assessment_state": assessment_state,
                    "asset_scope": _decode(row["asset_scope"], []),
                    "completion_conditions": _decode(row["completion_conditions"], []),
                    "coverage": coverage, "gaps": gaps,
                    "intents": [intent_id for intent_id, _ in linked],
                    "evidence_refs": sorted({ref for c in coverage for ref in c["evidence_refs"]})})
            out["resource_leases"] = [dict(r) for r in db.execute(
                "SELECT l.resource, l.state, l.owner, k.intent_id FROM resource_leases l "
                "LEFT JOIN intent_contracts k ON k.node_id=l.node_id ORDER BY l.resource")]
            for row in db.execute("SELECT id, owner, score, detail, decided_at FROM scheduling_decisions "
                                  "ORDER BY id DESC LIMIT 100"):
                detail = _decode(row["detail"], {})
                out["scheduling"].append({
                    "intent_id": detail.get("intent_id"), "worker": row["owner"], "score": row["score"],
                    "decided_at": row["decided_at"], "rationale": (detail.get("score") or {}).get("rationale"),
                    "components": (detail.get("score") or {}).get("components"),
                    "considered": len(detail.get("considered") or []), "skipped": detail.get("skipped") or [],
                    "leases": detail.get("leases") or []})
            out["scheduling"].reverse()
            out["verification_feedback"] = [_decode(r[0], {}) for r in db.execute(
                "SELECT r.feedback FROM verification_reports r JOIN nodes n ON n.id=r.node_id "
                "WHERE r.feedback IS NOT NULL AND n.state='blocked' ORDER BY r.updated_at")]
    except sqlite3.Error:
        pass
    return out


_ROLES = ("strategy", "pentest", "verification")


def _pipeline(result: dict[str, Any], intents: list[dict[str, Any]], observations: list[dict[str, Any]],
              *, finished: bool | None = None) -> list[dict[str, Any]]:
    """Expose the run lifecycle without pretending a missing stage was completed."""
    phases = {item.get("attack_phase") for item in intents}
    judged = bool(result.get("completion_judgements") or result.get("verification_followups"))
    terminal = bool(result) if finished is None else finished
    return [
        {"id": "recon", "status": "completed" if "recon" in phases else "not_started"},
        {"id": "validation", "status": "completed" if "exploitation" in phases else "not_started"},
        {"id": "impact", "status": "completed" if judged else "not_started"},
        {"id": "evidence", "status": "completed" if observations else "not_started"},
        {"id": "cleanup", "status": "completed" if terminal else "pending"},
        {"id": "report", "status": "completed" if terminal else "pending"},
        {"id": "revalidation", "status": "completed" if result.get("retest_run_id") else "not_started"},
    ]


def build(root: Path) -> dict[str, Any]:
    run_dirs = _run_dirs(root)
    if not run_dirs:
        return {"available": False, "reason": "no_task_data"}
    run_dir = run_dirs[-1]
    stored = _stored_intents(run_dir / "tasks.sqlite3")
    stored_result = _read_json(run_dir / "worker-results.json") or {}
    live_observations = _read_jsonl(run_dir / "worker-observations.jsonl")
    # A live stream is observable evidence, not a terminal result. Keep the lifecycle and report
    # fields honest while still exposing the observations to the Console during the Run.
    result = stored_result or {"worker_observations": live_observations}
    finished = bool(stored_result)
    spans = result.get("worker_spans") or []
    judgements = {item.get("intent_id"): item for item in result.get("completion_judgements") or []
                  if isinstance(item, dict)}
    observations = [item for item in result.get("worker_observations") or [] if isinstance(item, dict)]
    by_node: dict[Any, list[dict[str, Any]]] = {}
    for item in observations:
        by_node.setdefault(item.get("intent_id"), []).append(item)
    span_by_node: dict[Any, dict[str, Any]] = {}
    for span in spans:
        span_by_node[span.get("task_node_id")] = span  # the latest attempt of that intent

    intents = []
    for item in stored:
        span = span_by_node.get(item["node_id"]) or {}
        judgement = judgements.get(item["intent_id"])
        own = by_node.get(item["node_id"], [])
        intents.append({
            **{key: value for key, value in item.items() if key != "node_id" and key != "summary"},
            "worker": span.get("worker") or item["worker"],
            "started_at": span.get("started_at"), "ended_at": span.get("ended_at"),
            "execution": "running" if item["state"] == "running" else item["state"],
            "completion": None if judgement is None else {
                key: judgement.get(key) for key in (
                    "complete", "reason", "basis", "trust", "unmet", "unjudged_conditions",
                    "evidence_observation_ids", "partial_observation_ids")},
            "observation_ids": [o.get("observation_id") for o in own],
        })

    workers: dict[str, dict[str, Any]] = {}
    for item in intents:
        name = item.get("worker")
        if not name:
            continue
        entry = workers.setdefault(name, {"worker": name, "intents": [], "current_intent": None, "observations": 0})
        entry["intents"].append(item["intent_id"])
        if item["state"] == "running":
            entry["current_intent"] = item["intent_id"]
        entry["observations"] += len(item["observation_ids"])

    usage = result.get("usage") or {}
    by_agent = usage.get("by_agent") or {}
    by_role = usage.get("by_role") or {}
    shadow = result.get("verification_shadow") or {}
    ledger = _stored_ledger(run_dir / "tasks.sqlite3")
    progress = result.get("progress") or {}
    verification_judgements = [item for item in result.get("completion_judgements") or [] if isinstance(item, dict)]
    followups = result.get("verification_followups") or []
    reason = result.get("termination_reason")
    roles = result.get("agent_roles") or {}
    agent_records = {
        "strategy": {"component": roles.get("strategy"), "model": True,
                     "calls": (by_role.get("strategy") or {}).get("calls"),
                     "total_tokens": (by_role.get("strategy") or {}).get("total_tokens"),
                     "cost_usd": (by_role.get("strategy") or {}).get("cost_usd")},
        "pentest": {"component": roles.get("pentest"), "model": "constraint self-check only",
                    "executions": len(spans), "calls": (by_role.get("pentest") or {}).get("calls", 0),
                    "total_tokens": (by_role.get("pentest") or {}).get("total_tokens"),
                    "cost_usd": (by_role.get("pentest") or {}).get("cost_usd")},
        "verification": {"component": roles.get("verification"), "model": "only for free-text conditions, when enabled",
                         "judgements": len(verification_judgements),
                         "calls": (by_role.get("verification") or {}).get("calls", 0),
                         "total_tokens": (by_role.get("verification") or {}).get("total_tokens"),
                         "cost_usd": (by_role.get("verification") or {}).get("cost_usd")},
        "orchestrator": {"component": roles.get("orchestrator"), "model": False},
    } if finished else None
    return {
        "available": True,
        "finished": finished,
        "worker_count": result.get("worker_count"),
        "workers": list(workers.values()),
        "intents": intents,
        "pipeline": _pipeline(result, intents, observations, finished=finished),
        "observations": [{key: item.get(key) for key in (
            "observation_id", "intent_id", "tool", "target", "outcome", "observation_status", "status_code",
            "evidence_sha256", "source", "safe_proof",
            # What the ActionBoundary itself decided, kept on the stored record: the raw status, the policy reference and its reason.
            "boundary_status", "policy_ref", "policy_reason", "action_id", "detail",
            # Keep the response provenance and filter stage visible to the Console.
            "response_source", "communication_status", "filter_status")} for item in observations],
        # Workers here make no model calls; the model use that exists is attributed to the agent that made it.
        "agents": agent_records,
        "objectives": _concluded_objectives(ledger["objectives"], result if finished else {}),
        # The customer outcome per goal (met / partially_met / unmet / inconclusive / policy_limited, with the reason) and
        # every completion claim with its independent judgement, as the Agent recorded them when the Run ended.
        "goal_states": result.get("goal_states") if finished else None,
        "goal_claims": result.get("goal_claims") if finished else None,
        # The Agent's declared capability boundary is part of the stored Run contract.
        "capability_contract": result.get("capability_contract") if finished else None,
        "scheduling": ledger["scheduling"],
        # Waiting because of a shared resource is read from the intent's stored reason, never inferred.
        "resources": {"leases": ledger["resource_leases"] or result.get("resource_leases") or [],
                      "waiting": [{"intent_id": i["intent_id"], "reason": i["status_reason"]} for i in intents
                                  if i["state"] == "open" and str(i.get("status_reason") or "").startswith("resource_conflict")]},
        "verification": {
            "judgements": [{key: item.get(key) for key in (
                "intent_id", "intent_ref", "objective_id", "verdict", "reason", "evidence_refs", "missing_evidence",
                "verification_limits", "request_more", "semantic")} for item in verification_judgements],
            "feedback": ledger["verification_feedback"], "followups": followups},
        "progress": {"stall_rounds": progress.get("stall_rounds"), "events": progress.get("events") or [],
                     "ever_progressed": progress.get("ever_progressed")} if finished else None,
        "model_usage": {"by_agent": by_agent, "by_role": by_role, "total_tokens": usage.get("total_tokens"), "cost_usd": usage.get("cost_usd"),
                        "cost_complete": usage.get("cost_complete"),
                        # The Agent's own budget ledger at the end of the Run: configured, used, reserved (calls in flight), remaining, exhausted.
                        "budget_state": usage.get("budget_state"),
                        "per_worker": None,
                        "per_worker_note": "Workers call tools, not a model; token and cost are attributed per agent role."},
        "finding_verification": {"mode": shadow.get("mode"), "metrics": shadow.get("metrics"),
                                 "results": [{"verdict": (r.get("verdict") or {}).get("verdict"),
                                              "error": r.get("error")} for r in shadow.get("results") or []]}
        if shadow else None,
        "termination": {"status": result.get("status"), "reason": reason,
                        # goal_completed and partial_complete are different outcomes and are never merged.
                        "outcome": ("goal_completed" if reason == "goal_completed" else
                                    "partial_complete" if reason == "partial_complete" else
                                    "safety_ceiling" if reason == "safety_step_limit" else "incomplete"),
                        "error": result.get("error"), "error_code": result.get("error_code"),
                        "goal_met": result.get("goal_met"), "open_goals": result.get("open_goals")} if finished else None,
        "scheduler": result.get("scheduler") if finished else None,
    }
