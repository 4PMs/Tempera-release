"""Versioned task storage for bounded offensive candidate review results."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from tempera.agent.offensive_review import _STATUSES, validate_candidate
from tempera.agent.runner import load_assessment_config_ref
from tempera.db.tasks import TaskStore


def _schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS offensive_candidate_reviews (
        id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL REFERENCES tasks(id),
        candidate_id TEXT NOT NULL, candidate_sha256 TEXT NOT NULL,
        result_sha256 TEXT NOT NULL, status TEXT NOT NULL, result_json TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(task_id,candidate_id,candidate_sha256,result_sha256)
    )""")


def save_review(run_dir: Path, candidate: dict, result: dict) -> dict:
    raw = validate_candidate(candidate)
    refs = result.get("evidence_refs") if isinstance(result, dict) else None
    if (not isinstance(result, dict)
            or set(result) != {"candidate_id", "status", "summary", "rationale",
                               "evidence_refs", "limitations"}
            or result["candidate_id"] != candidate["id"]
            or result["status"] not in _STATUSES
            or not isinstance(result["summary"], str) or not result["summary"].strip()
            or not isinstance(result["rationale"], str) or not result["rationale"].strip()
            or not isinstance(refs, list) or any(not isinstance(ref, str) for ref in refs)
            or len(refs) != len(set(refs))
            or any(ref not in {item["ref"] for item in candidate["evidence"]} for ref in refs)
            or not isinstance(result["limitations"], list)
            or any(not isinstance(item, str) for item in result["limitations"])
            or result["status"] == "confirmed_static" and candidate["kind"] != "source"):
        raise ValueError("review result does not match candidate")
    digest = hashlib.sha256(raw).hexdigest()
    encoded = json.dumps(result, ensure_ascii=False, sort_keys=True).encode("utf-8")
    if len(encoded) > 32 * 1024:
        raise ValueError("review result exceeds limit")
    result_digest = hashlib.sha256(encoded).hexdigest()
    run_dir = Path(run_dir)
    task_id = load_assessment_config_ref(run_dir)["task_id"]
    store = TaskStore(run_dir / "tasks.sqlite3")
    with store._connect() as db:
        store._task(db, task_id)
        _schema(db)
        db.execute("INSERT OR IGNORE INTO offensive_candidate_reviews"
                   "(task_id,candidate_id,candidate_sha256,result_sha256,status,result_json) "
                   "VALUES(?,?,?,?,?,?)",
                   (task_id, candidate["id"], digest, result_digest, result["status"],
                    encoded.decode("utf-8")))
        row = db.execute("SELECT id,task_id,candidate_id,candidate_sha256,result_sha256,"
                         "status,created_at "
                         "FROM offensive_candidate_reviews WHERE task_id=? AND candidate_id=? "
                         "AND candidate_sha256=? AND result_sha256=?",
                         (task_id, candidate["id"], digest, result_digest)).fetchone()
        return dict(row)


def list_reviews(run_dir: Path) -> list[dict]:
    run_dir = Path(run_dir)
    task_id = load_assessment_config_ref(run_dir)["task_id"]
    store = TaskStore(run_dir / "tasks.sqlite3", readonly=True)
    with store._connect(write=False) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                          "AND name='offensive_candidate_reviews'").fetchone():
            return []
        result = []
        for row in db.execute("SELECT * FROM offensive_candidate_reviews WHERE task_id=? "
                              "ORDER BY id", (task_id,)):
            item = dict(row)
            item["result"] = json.loads(item.pop("result_json"))
            result.append(item)
        return result
