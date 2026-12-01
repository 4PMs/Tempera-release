"""Released HTTP traffic metadata for approved task actions.

This is the first local capture path for traffic/traffic.go. It records only
the request digest, execution action ID, and the response blob released by
ActionBoundary. Only filtered bytes are persisted.
"""
from __future__ import annotations

from pathlib import Path

from tempera.agent.action_boundary import ActionOutcome
from tempera.db.tasks import TaskStore
from tempera.evidence.store import EvidenceStore


def record_filtered_traffic(store: TaskStore, task_id: int, intent_id: int,
                            request_digest: str, status_code: int,
                            body: bytes, *, action_id: str | None = None) -> str:
    if (len(request_digest) != 64 or any(c not in "0123456789abcdef" for c in request_digest)
            or type(status_code) is not int or not 100 <= status_code <= 599):
        raise ValueError("invalid filtered traffic metadata")
    digest = EvidenceStore(store.path.parent / "evidence", store).put_response(
        ActionOutcome("filtered", "allow", status_code, body))
    with store._connect() as db:
        task = store._task(db, task_id)
        if not db.execute("SELECT 1 FROM nodes WHERE id=? AND exploration_id=? "
                          "AND kind='intent' AND state='running'",
                          (intent_id, task["exploration_id"])).fetchone():
            raise ValueError("traffic requires a running task intent")
        db.execute("""CREATE TABLE IF NOT EXISTS traffic_captures (
            id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL REFERENCES tasks(id),
            intent_id INTEGER NOT NULL REFERENCES nodes(id),
            action_id TEXT,
            request_digest TEXT NOT NULL, status_code INTEGER NOT NULL,
            response_sha256 TEXT NOT NULL REFERENCES evidence_objects(sha256),
            captured_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""")
        columns = {row[1] for row in db.execute("PRAGMA table_info(traffic_captures)")}
        if "action_id" not in columns:
            db.execute("ALTER TABLE traffic_captures ADD COLUMN action_id TEXT")
        db.execute("INSERT INTO traffic_captures(task_id,intent_id,action_id,request_digest,"
                   "status_code,response_sha256) VALUES(?,?,?,?,?,?)",
                   (task_id, intent_id, action_id, request_digest, status_code, digest))
    return digest


def list_traffic(run_dir: Path) -> list[dict]:
    store = TaskStore(Path(run_dir) / "tasks.sqlite3", readonly=True)
    with store._connect(write=False) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                          "AND name='traffic_captures'").fetchone():
            return []
        return [dict(row) for row in db.execute(
            "SELECT id,task_id,intent_id,action_id,request_digest,status_code,response_sha256,"
            "captured_at FROM traffic_captures ORDER BY id")]
