"""Immutable review history for follow-up checks of a stored ARTEX Finding."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import yaml

from tempera.agent.action_boundary import (
    ActionBoundary,
    ActionScope,
    HttpAction,
    RequestsHttpTransport,
)
from tempera.agent.config import http_scope_options
from tempera.agent.runner import _MetadataOnlyFilter, load_assessment_config_ref
from tempera.db.tasks import TaskStore
from tempera.evidence.store import EvidenceStore
from tempera.roe_rs.response_filter import build_response_filter


def _schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS finding_retests (
        id INTEGER PRIMARY KEY,
        finding_id INTEGER NOT NULL REFERENCES finding_records(id),
        status TEXT NOT NULL CHECK(status IN ('pending','completed')),
        notes TEXT NOT NULL, snapshot_json TEXT NOT NULL,
        verdict TEXT NOT NULL DEFAULT '', summary TEXT NOT NULL DEFAULT '',
        evidence_sha256 TEXT REFERENCES evidence_objects(sha256),
        child_task_id INTEGER REFERENCES tasks(id),
        execution_status TEXT NOT NULL DEFAULT '',
        observed_sha256 TEXT REFERENCES evidence_objects(sha256),
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, finished_at TEXT
    )""")
    columns = {row[1] for row in db.execute("PRAGMA table_info(finding_retests)")}
    if "child_task_id" not in columns:
        db.execute("ALTER TABLE finding_retests ADD COLUMN child_task_id INTEGER REFERENCES tasks(id)")
    if "execution_status" not in columns:
        db.execute("ALTER TABLE finding_retests ADD COLUMN execution_status TEXT NOT NULL DEFAULT ''")
    if "observed_sha256" not in columns:
        db.execute("ALTER TABLE finding_retests ADD COLUMN observed_sha256 TEXT REFERENCES evidence_objects(sha256)")
    db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS one_pending_finding_retest
                  ON finding_retests(finding_id) WHERE status='pending'""")


def _public(row) -> dict:
    result = dict(row)
    result.pop("snapshot_json", None)
    return result


def start_retest(run_dir: Path, finding_id: int, notes: str = "") -> dict:
    if type(finding_id) is not int or finding_id < 1:
        raise ValueError("finding ID must be positive")
    if not isinstance(notes, str) or len(notes) > 4000:
        raise ValueError("retest notes must be at most 4000 characters")
    database = Path(run_dir) / "tasks.sqlite3"
    if not database.is_file():
        raise ValueError("assessment task database not found")
    store = TaskStore(database)
    with store._connect() as db:
        _schema(db)
        finding = db.execute("SELECT * FROM finding_records WHERE id=?", (finding_id,)).fetchone()
        if finding is None:
            raise ValueError("finding not found")
        active = db.execute("SELECT * FROM finding_retests WHERE finding_id=? AND status='pending'",
                            (finding_id,)).fetchone()
        if active is not None:
            return {**_public(active), "created": False}
        task = store._task(db, finding["task_id"])
        snapshot = {
            "finding": dict(finding),
            "evidence": [dict(row) for row in db.execute(
                "SELECT sha256,role,position FROM finding_evidence "
                "WHERE finding_id=? ORDER BY position", (finding_id,))],
            "asset_ids": [row[0] for row in db.execute(
                "SELECT asset_id FROM finding_assets WHERE finding_id=? ORDER BY asset_id",
                (finding_id,))],
            "constraints": [dict(row) for row in db.execute(
                "SELECT kind,text,origin FROM constraints WHERE exploration_id=? ORDER BY id",
                (task["exploration_id"],))],
        }
        retest_id = db.execute(
            "INSERT INTO finding_retests(finding_id,status,notes,snapshot_json) "
            "VALUES(?,'pending',?,?)",
            (finding_id, notes.strip(), json.dumps(snapshot, ensure_ascii=False)),
        ).lastrowid
        row = db.execute("SELECT * FROM finding_retests WHERE id=?", (retest_id,)).fetchone()
        return {**_public(row), "created": True}


def finish_retest(run_dir: Path, retest_id: int, *, verdict: str, summary: str,
                  evidence_sha256: str | None = None) -> dict:
    if type(retest_id) is not int or retest_id < 1:
        raise ValueError("retest ID must be positive")
    if verdict not in ("fixed", "still_present", "inconclusive"):
        raise ValueError("retest verdict is invalid")
    if not isinstance(summary, str) or not 1 <= len(summary.strip()) <= 3000:
        raise ValueError("retest summary must contain 1 to 3000 characters")
    database = Path(run_dir) / "tasks.sqlite3"
    if not database.is_file():
        raise ValueError("assessment task database not found")
    store = TaskStore(database)
    evidence = EvidenceStore(Path(run_dir) / "evidence", store)
    if evidence_sha256 is not None:
        evidence.read(evidence_sha256)
    with store._connect() as db:
        _schema(db)
        row = db.execute("SELECT * FROM finding_retests WHERE id=?", (retest_id,)).fetchone()
        if row is None or row["status"] != "pending":
            raise ValueError("retest is not pending")
        original = {item["sha256"] for item in json.loads(row["snapshot_json"])["evidence"]}
        if verdict != "inconclusive" and (evidence_sha256 is None
                                          or evidence_sha256 in original):
            raise ValueError("fixed or still-present verdict needs new filtered evidence")
        if row["child_task_id"] is not None and verdict != "inconclusive" and (
                row["execution_status"] != "filtered"
                or evidence_sha256 != row["observed_sha256"]):
            raise ValueError("retest verdict must cite its own filtered execution")
        db.execute("UPDATE finding_retests SET status='completed',verdict=?,summary=?,"
                   "evidence_sha256=?,finished_at=CURRENT_TIMESTAMP WHERE id=?",
                   (verdict, summary.strip(), evidence_sha256, retest_id))
        return _public(db.execute("SELECT * FROM finding_retests WHERE id=?",
                                  (retest_id,)).fetchone())


def list_retests(run_dir: Path, finding_id: int) -> list[dict]:
    if type(finding_id) is not int or finding_id < 1:
        raise ValueError("finding ID must be positive")
    store = TaskStore(Path(run_dir) / "tasks.sqlite3", readonly=True)
    with store._connect(write=False) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                          "AND name='finding_retests'").fetchone():
            return []
        return [_public(row) for row in db.execute(
            "SELECT * FROM finding_retests WHERE finding_id=? ORDER BY id", (finding_id,))]


def execute_retest(run_dir: Path, retest_id: int, url: str, *, transport=None,
                   response_filter=None) -> dict:
    """Execute one newly linked GET check; never replay a reserved/finished request."""
    if type(retest_id) is not int or retest_id < 1 or not isinstance(url, str) or not url.strip():
        raise ValueError("retest ID and URL are required")
    action = HttpAction("GET", url, "Recheck Finding")
    action.validate()
    run_dir = Path(run_dir)
    metadata = load_assessment_config_ref(run_dir)
    config_path = Path(metadata["config_path"])
    if (not config_path.is_file()
            or hashlib.sha256(config_path.read_bytes()).hexdigest() != metadata["config_sha256"]):
        raise ValueError("assessment config changed; refusing to retest")
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    from tempera_agent_cli.cli import inspect_config

    summary = inspect_config(config_path)
    if not isinstance(summary["target"], str):
        raise TypeError("retest requires an HTTP assessment")
    rules, variants = http_scope_options(config)
    fields = summary["scope"]
    scope = ActionScope(tuple(fields["hosts"]), tuple(fields["protocols"]),
                        tuple(fields["ports"]), http_rules=rules,
                        allow_read_query_value_variants=variants)
    if response_filter is None:
        response_filter = build_response_filter(config.get("roe_rs"),
                                                base_dir=config_path.parent) or _MetadataOnlyFilter()
    if transport is None:
        transport = RequestsHttpTransport(timeout_seconds=float(
            config["runtime"].get("request_timeout_seconds", 10)))
    store = TaskStore(run_dir / "tasks.sqlite3")
    with store._connect() as db:
        _schema(db)
        row = db.execute("SELECT * FROM finding_retests WHERE id=?", (retest_id,)).fetchone()
        if row is None or row["status"] != "pending":
            raise ValueError("retest is not pending")
        if row["child_task_id"] is not None:
            raise ValueError("retest execution was already started")
        original_task_id = db.execute("SELECT task_id FROM finding_records WHERE id=?",
                                      (row["finding_id"],)).fetchone()[0]
        snapshot = json.loads(row["snapshot_json"])
        child_id = store._create(db, f"Retest Finding {row['finding_id']}",
                                 "Observe the Finding again", (original_task_id,),
                                 int(config["runtime"].get("max_run_seconds", 0)))
        db.execute("UPDATE finding_retests SET child_task_id=?,execution_status='reserved' "
                   "WHERE id=?", (child_id, retest_id))
    intent_id = None
    try:
        store.admit(child_id, ready=True)
        store.bootstrap(child_id, goals=[], constraints=tuple(
            (item["kind"], item["text"]) for item in snapshot["constraints"]))
        store.stamp_first_run(child_id)
        intent_id = store.add_intent(child_id, f"Recheck Finding {row['finding_id']}")
        if not store.claim_intent(child_id, intent_id, "retest-worker"):
            raise ValueError("retest task could not claim its intent")
        boundary = ActionBoundary(store, scope, response_filter, transport)
        outcome = boundary.execute(child_id, intent_id, "retest-worker", action)
        digest = None
        if outcome.status == "filtered":
            digest = EvidenceStore(run_dir / "evidence", store).put_response(outcome)
            store.add_observation(child_id, intent_id,
                                  f"HTTP {outcome.status_code}; filtered body sha256={digest}")
        store.finish_intent(child_id, intent_id,
                            "done" if outcome.status == "filtered" else "blocked")
        store.set_terminal(child_id, "done" if outcome.status == "filtered" else "failed")
    except Exception:
        if intent_id is not None:
            store.finish_intent(child_id, intent_id, "blocked")
        store.set_terminal(child_id, "failed")
        with store._connect() as db:
            db.execute("UPDATE finding_retests SET execution_status='failed' WHERE id=?",
                       (retest_id,))
        raise
    with store._connect() as db:
        db.execute("UPDATE finding_retests SET execution_status=?,observed_sha256=? "
                   "WHERE id=? AND child_task_id=?", (outcome.status, digest, retest_id, child_id))
    return {"retest_id": retest_id, "task_id": child_id, "status": outcome.status,
            "status_code": outcome.status_code, "evidence_sha256": digest}
