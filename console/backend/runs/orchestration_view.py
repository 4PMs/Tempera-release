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


def build(root: Path) -> dict[str, Any]:
    run_dirs = _run_dirs(root)
    if not run_dirs:
        return {"available": False, "reason": "no_task_data"}
    run_dir = run_dirs[-1]
    stored = _stored_intents(run_dir / "tasks.sqlite3")
    result = _read_json(run_dir / "worker-results.json") or {}
    finished = bool(result)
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
    shadow = result.get("verification_shadow") or {}
    return {
        "available": True,
        "finished": finished,
        "worker_count": result.get("worker_count"),
        "workers": list(workers.values()),
        "intents": intents,
        "observations": [{key: item.get(key) for key in (
            "observation_id", "intent_id", "tool", "target", "outcome", "observation_status", "status_code",
            "evidence_sha256", "source", "safe_proof")} for item in observations],
        # Workers here make no model calls; the model use that exists is attributed to the agent that made it.
        "model_usage": {"by_agent": by_agent, "total_tokens": usage.get("total_tokens"), "cost_usd": usage.get("cost_usd"),
                        "cost_complete": usage.get("cost_complete"),
                        "per_worker": None,
                        "per_worker_note": "Workers call tools, not a model; token and cost are attributed per agent role."},
        "finding_verification": {"mode": shadow.get("mode"), "metrics": shadow.get("metrics"),
                                 "results": [{"verdict": (r.get("verdict") or {}).get("verdict"),
                                              "error": r.get("error")} for r in shadow.get("results") or []]}
        if shadow else None,
        "termination": {"status": result.get("status"), "reason": result.get("termination_reason"),
                        "error": result.get("error"), "error_code": result.get("error_code"),
                        "goal_met": result.get("goal_met"), "open_goals": result.get("open_goals")} if finished else None,
        "scheduler": result.get("scheduler") if finished else None,
    }
