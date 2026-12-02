"""Priority-ordered HTTP action intercept rules with one-shot approval.

Ports the deterministic allow/deny/ask branch of ARTEX intercept/intercept.go.
The model fallback, arbitrary tools and live proxy are separate components.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from tempera.db.tasks import TaskStore


def _schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS intercept_rules (
        id INTEGER PRIMARY KEY, priority INTEGER NOT NULL, match_type TEXT NOT NULL,
        pattern TEXT NOT NULL, action TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS intercept_pending (
        id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL REFERENCES tasks(id),
        intent_id INTEGER NOT NULL REFERENCES nodes(id), action_digest TEXT NOT NULL,
        action_summary TEXT,
        state TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        decided_at TEXT, UNIQUE(task_id,intent_id,action_digest)
    )""")
    columns = {row["name"] for row in db.execute("PRAGMA table_info(intercept_pending)")}
    for name in ("action_summary", "reason", "decided_by"):
        if name not in columns:
            db.execute(f"ALTER TABLE intercept_pending ADD COLUMN {name} TEXT")
    if "human_only" not in columns:
        db.execute("ALTER TABLE intercept_pending ADD COLUMN human_only INTEGER NOT NULL DEFAULT 0")
    # An Impact-aware RoE `require_approval` is a person's decision. The rule lives in the database, so no caller (the AI judge,
    # another worker, a script) can approve or reject such a row by any path other than a person's decision.
    db.execute("""CREATE TRIGGER IF NOT EXISTS intercept_human_only_decide BEFORE UPDATE OF state, decided_by ON intercept_pending
        WHEN OLD.human_only=1 AND NEW.state IN ('approved','denied') AND COALESCE(NEW.decided_by,'')<>'human'
        BEGIN SELECT RAISE(ABORT,'this approval is for a person to decide'); END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS intercept_human_only_insert BEFORE INSERT ON intercept_pending
        WHEN NEW.human_only=1 AND NEW.state IN ('approved','denied') AND COALESCE(NEW.decided_by,'')<>'human'
        BEGIN SELECT RAISE(ABORT,'this approval is for a person to decide'); END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS intercept_human_only_keep BEFORE UPDATE OF human_only ON intercept_pending
        WHEN OLD.human_only=1 AND NEW.human_only=0
        BEGIN SELECT RAISE(ABORT,'the person-only requirement cannot be removed'); END""")


def _summary(action) -> str:
    parsed = urlsplit(action.url)
    query_names = sorted({name for name, _ in parse_qsl(parsed.query, keep_blank_values=True)}
                         | set(action.query))
    body_names = sorted(action.body) if isinstance(action.body, dict) else []
    value = {"method": action.method, "origin": f"{parsed.scheme}://{parsed.netloc}",
             "path": parsed.path or "/", "query_names": query_names,
             "body_kind": action.body_kind, "body_names": body_names,
             "body_sha256": hashlib.sha256(action.payload.wire_body()).hexdigest()
             if action.body_kind != "none" else None}
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def add_rule(run_dir: Path, *, priority: int, match_type: str, pattern: str,
             action: str) -> dict:
    if type(priority) is not int or not -10000 <= priority <= 10000:
        raise ValueError("intercept priority is invalid")
    if match_type not in ("exact", "contains", "regex") or action not in ("allow", "deny", "ask"):
        raise ValueError("intercept match type or action is invalid")
    if not isinstance(pattern, str) or not 1 <= len(pattern) <= 1000:
        raise ValueError("intercept pattern is invalid")
    if match_type == "regex":
        re.compile(pattern)
    store = TaskStore(Path(run_dir) / "tasks.sqlite3")
    with store._connect() as db:
        _schema(db)
        rule_id = db.execute("INSERT INTO intercept_rules(priority,match_type,pattern,action) "
                             "VALUES(?,?,?,?)", (priority, match_type, pattern, action)).lastrowid
        return dict(db.execute("SELECT * FROM intercept_rules WHERE id=?", (rule_id,)).fetchone())


def list_rules(run_dir: Path) -> list[dict]:
    store = TaskStore(Path(run_dir) / "tasks.sqlite3", readonly=True)
    with store._connect(write=False) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                          "AND name='intercept_rules'").fetchone():
            return []
        return [dict(row) for row in db.execute(
            "SELECT * FROM intercept_rules ORDER BY priority DESC,id ASC")]


def review_action(store: TaskStore, task_id: int, intent_id: int, action, *,
                  require_approval: bool = False, human_only: bool = False) -> tuple[str, int | None]:
    """Return allow, deny or ask; approved pending rows authorize only one exact action.

    `human_only` marks an approval that only a person may give (an Impact-aware RoE `require_approval`)."""
    require_approval = require_approval or human_only
    target = f"{action.method} {action.url}"
    digest = action.fingerprint()
    with store._connect() as db:
        _schema(db)
        row = db.execute("SELECT * FROM intercept_pending WHERE task_id=? AND intent_id=? "
                         "AND action_digest=?", (task_id, intent_id, digest)).fetchone()
        if row is not None:
            if row["state"] == "approved":
                if human_only and row["decided_by"] != "human":
                    return "deny", row["id"]  # a row somebody else approved is not a person's approval
                return "allow", row["id"]
            if row["state"] in ("denied", "consumed", "timed_out"):
                return "deny", row["id"]  # a timed-out request is not asked again, and is never run
            if row["state"] == "expired":
                # Closed because its agent process ended (a pause, a restart): it was never decided, so it is not an approval. The same action
                # asked again by the same intent is a new request for a person; it used to fail on the row's unique key.
                db.execute("UPDATE intercept_pending SET state='pending',decided_at=NULL,decided_by=NULL,reason=NULL WHERE id=?",
                           (row["id"],))
                return "ask", row["id"]
            if row["state"] == "pending":
                return "ask", row["id"]
        # A denial holds for the whole task: the identical action proposed again under another intent is not asked again.
        refused = db.execute("SELECT id FROM intercept_pending WHERE task_id=? AND action_digest=? "
                             "AND state IN ('denied','timed_out') ORDER BY id LIMIT 1", (task_id, digest)).fetchone()
        if refused is not None:
            return "deny", refused["id"]
        for rule in db.execute("SELECT * FROM intercept_rules WHERE enabled=1 "
                               "ORDER BY priority DESC,id ASC"):
            pattern = rule["pattern"]
            hit = (target == pattern if rule["match_type"] == "exact" else
                   pattern in target if rule["match_type"] == "contains" else
                   re.search(pattern, target) is not None)
            if not hit:
                continue
            if rule["action"] == "deny":
                return "deny", None
            if rule["action"] == "allow" and require_approval:
                break
            if rule["action"] != "ask":
                return rule["action"], None
            pending_id = db.execute(
                "INSERT INTO intercept_pending(task_id,intent_id,action_digest,action_summary,state,human_only) "
                "VALUES(?,?,?,?,'pending',?)", (task_id, intent_id, digest,
                                                _summary(action), int(human_only))).lastrowid
            return "ask", pending_id
        if require_approval:
            pending_id = db.execute(
                "INSERT INTO intercept_pending(task_id,intent_id,action_digest,action_summary,state,human_only) "
                "VALUES(?,?,?,?,'pending',?)", (task_id, intent_id, digest,
                                                _summary(action), int(human_only))).lastrowid
            return "ask", pending_id
    return "allow", None


def consume_approval(store: TaskStore, pending_id: int) -> None:
    with store._connect() as db:
        if not db.execute("UPDATE intercept_pending SET state='consumed' "
                          "WHERE id=? AND state='approved'", (pending_id,)).rowcount:
            raise ValueError("intercept approval is unavailable")


def list_pending(run_dir: Path) -> list[dict]:
    store = TaskStore(Path(run_dir) / "tasks.sqlite3", readonly=True)
    with store._connect(write=False) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                          "AND name='intercept_pending'").fetchone():
            return []
        result = []
        for row in db.execute("SELECT * FROM intercept_pending ORDER BY id"):
            item = dict(row)
            item["action_summary"] = (json.loads(item["action_summary"])
                                      if item["action_summary"] else None)
            result.append(item)
        return result


def decide_pending(run_dir: Path, pending_id: int, *, approved: bool, decided_by: str = "human",
                   reason: str | None = None) -> dict:
    if (type(pending_id) is not int or pending_id < 1 or type(approved) is not bool
            or decided_by not in ("human", "aitl")):
        raise ValueError("pending decision is invalid")
    store = TaskStore(Path(run_dir) / "tasks.sqlite3")
    with store._connect() as db:
        _schema(db)
        state = "approved" if approved else "denied"
        try:
            changed = db.execute("UPDATE intercept_pending SET state=?,decided_at=CURRENT_TIMESTAMP,decided_by=?,"
                                 "reason=COALESCE(?,reason) WHERE id=? AND state='pending'",
                                 (state, decided_by, reason, pending_id)).rowcount
        except sqlite3.IntegrityError as exc:  # the human-only trigger
            raise ValueError("this approval is for a person to decide") from exc
        if not changed:
            raise ValueError("intercept pending action is unavailable")
        return dict(db.execute("SELECT * FROM intercept_pending WHERE id=?",
                               (pending_id,)).fetchone())
