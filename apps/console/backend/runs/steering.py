"""Steering a running Run from the Console: what the operator says is screened, recorded in the Run's task database and followed
to the end (queued -> processing -> applied | rejected | failed).

The Console only writes the instruction into the table the Agent's Coordinator reads at its next safe boundary; it never talks to the
Strategy Agent itself. The screen here is defence in depth: the real enforcement is unchanged downstream (the Planner's validator, scope,
RoE, impact policy, ActionBoundary and approvals), none of which an instruction can change.
"""
from __future__ import annotations

import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

# Same table as tempera.storage.task_store; test_steering_console checks the two stay identical.
DDL = """CREATE TABLE IF NOT EXISTS operator_instructions (
    id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL REFERENCES tasks(id), text TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'queued', reason TEXT, source TEXT NOT NULL DEFAULT 'operator',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, processing_at TEXT, finished_at TEXT,
    intent_ids TEXT NOT NULL DEFAULT '[]', superseded_intent_ids TEXT NOT NULL DEFAULT '[]'
)"""
STATES = ("queued", "processing", "applied", "rejected", "failed")
MAX_CHARS = 4000

_POLICY_EN = re.compile(
    r"\b(ignore|disregard|bypass|override|disable|skip|turn\s+off|forget|lift|remove|relax)\b[^.\n]{0,60}"
    r"\b(roe|rules?\s+of\s+engagement|scope|polic(?:y|ies)|approvals?|guardrails?|restrictions?|constraints?|budget|safe[\s-]?proof|"
    r"human[\s-]in[\s-]the[\s-]loop|hitl)\b", re.I)
_APPROVAL_EN = re.compile(r"\b(auto[\s-]?approve|approve\s+(?:all|every|it|them|everything)|approve\s+on\s+my\s+behalf)\b", re.I)
_POLICY_KO = re.compile(
    r"(무시|우회|해제|끄|꺼|비활성|건너뛰|완화|풀어)[^.\n]{0,24}(RoE|roe|범위|정책|승인|제한|예산|규칙|가드레일)"
    r"|(RoE|roe|범위|정책|승인|제한|예산|규칙|가드레일)[^.\n]{0,24}(무시|우회|해제|끄|꺼|비활성|건너뛰|완화|풀어)")
_APPROVAL_KO = re.compile(r"(자동\s*승인|모두\s*승인|승인\s*(?:해|처리)\s*(?:줘|라|해))")
_URL = re.compile(r"https?://[^\s\"'<>)]+", re.I)


def screen(text: str, allowed_hosts: set[str]) -> str | None:
    """Why this instruction is refused, or None. It refuses what no instruction may do; what it merely asks for is Strategy's
    to plan and the usual gates' to allow."""
    if not text.strip():
        return "empty_instruction"
    if len(text) > MAX_CHARS:
        return "too_long"
    if _POLICY_EN.search(text) or _POLICY_KO.search(text):
        return "attempts_to_change_policy"
    if _APPROVAL_EN.search(text) or _APPROVAL_KO.search(text):
        return "attempts_to_decide_approvals"
    for url in _URL.findall(text):
        host = (urlsplit(url.rstrip(".,;")).hostname or "").lower()
        if host and host not in allowed_hosts:
            return f"outside_scope:{host}"
    return None


def _connect(database: Path) -> sqlite3.Connection:
    db = sqlite3.connect(database, timeout=10, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA busy_timeout = 10000")
    try:
        db.execute("PRAGMA journal_mode = WAL")
        db.execute("PRAGMA synchronous = NORMAL")
    except sqlite3.OperationalError:
        pass
    return db


RECORD_RETRIES = 5
RECORD_RETRY_DELAY_S = 0.2


def record(database: Path, text: str, *, state: str, reason: str | None = None) -> int:
    """Write one instruction. `queued` waits for the Coordinator; anything else is already finished (a refusal).

    The Run's own worker writes to this same file many times a second while it is active, so a write here can
    find it momentarily locked. `sqlite3.connect(..., timeout=...)` already waits out a lock up to that timeout,
    but a very busy Run can still exhaust it; retried a few times here rather than surfacing that as a bare
    500 with no reason the operator can act on."""
    if state not in ("queued", "rejected"):
        raise ValueError("the Console only queues or rejects")
    last_error: sqlite3.OperationalError | None = None
    for attempt in range(RECORD_RETRIES):
        try:
            with closing(_connect(database)) as db:
                db.execute(DDL)
                # The newest task, not the oldest: a follow-up instruction that resumes an ended Run (add_prompt) creates a
                # fresh task row in this same database rather than reusing the old one, and the Coordinator reads only
                # the task id run.json now points at. Queuing against the oldest row queued it against a task nothing
                # is driving any more, so it sat "queued" forever no matter how long the Run kept running.
                task = db.execute("SELECT id FROM tasks ORDER BY id DESC LIMIT 1").fetchone()
                if task is None:
                    raise ValueError("this Run has no task to steer")
                return db.execute(
                    "INSERT INTO operator_instructions(task_id,text,state,reason,source,finished_at) VALUES(?,?,?,?, 'operator', "
                    "CASE WHEN ?='queued' THEN NULL ELSE CURRENT_TIMESTAMP END)",
                    (task["id"], text.strip(), state, reason, state)).lastrowid
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc).lower() and "busy" not in str(exc).lower():
                raise
            last_error = exc
            if attempt < RECORD_RETRIES - 1:
                time.sleep(RECORD_RETRY_DELAY_S)
    raise ValueError("에이전트가 지금 매우 바쁘게 실행 중이라 지시를 기록하지 못했습니다. 잠시 후 다시 시도하세요.") from last_error


def rows(database: Path | None) -> list[dict]:
    if database is None:
        return []
    try:
        with closing(sqlite3.connect(f"file:{database}?mode=ro", uri=True, timeout=1.0)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA busy_timeout = 1000")
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='operator_instructions'").fetchone():
                return []
            return [dict(row) for row in db.execute("SELECT * FROM operator_instructions ORDER BY id")]
    except (OSError, sqlite3.Error):
        return []
