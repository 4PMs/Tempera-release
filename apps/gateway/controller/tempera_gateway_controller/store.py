from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


class SessionStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        with self.connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    run_id TEXT PRIMARY KEY,
                    request_hash TEXT NOT NULL,
                    request_json TEXT NOT NULL,
                    state TEXT NOT NULL,
                    response_json TEXT,
                    observer_json TEXT,
                    capture_json TEXT,
                    cursors_json TEXT,
                    result_json TEXT,
                    token_fingerprints_json TEXT NOT NULL,
                    warnings_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )

    def connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA journal_mode=WAL")
        return db

    def get(self, run_id: str) -> dict[str, Any] | None:
        with self.connect() as db:
            row = db.execute("SELECT * FROM sessions WHERE run_id=?", (run_id,)).fetchone()
        if row is None:
            return None
        item = dict(row)
        for key in (
            "request_json", "response_json", "observer_json", "capture_json", "cursors_json",
            "result_json", "token_fingerprints_json", "warnings_json",
        ):
            item[key.removesuffix("_json")] = json.loads(item.pop(key) or "null")
        return item

    def active_count(self) -> int:
        with self.connect() as db:
            row = db.execute(
                "SELECT COUNT(*) AS count FROM sessions WHERE state IN ('starting','running','finalizing')"
            ).fetchone()
        return int(row["count"])

    def insert(self, run_id: str, request: dict[str, Any], fingerprints: dict[str, str]) -> None:
        timestamp = now()
        with self._lock, self.connect() as db:
            db.execute(
                """INSERT INTO sessions(
                    run_id,request_hash,request_json,state,token_fingerprints_json,warnings_json,
                    created_at,updated_at
                ) VALUES(?,?,?,?,?,?,?,?)""",
                (
                    run_id,
                    hashlib.sha256(canonical(request).encode()).hexdigest(),
                    canonical(request),
                    "starting",
                    canonical(fingerprints),
                    "[]",
                    timestamp,
                    timestamp,
                ),
            )

    def update(self, run_id: str, **values: Any) -> None:
        columns: list[str] = []
        parameters: list[Any] = []
        json_fields = {"response", "observer", "capture", "cursors", "result", "warnings"}
        for key, value in values.items():
            column = f"{key}_json" if key in json_fields else key
            columns.append(f"{column}=?")
            parameters.append(canonical(value) if key in json_fields else value)
        columns.append("updated_at=?")
        parameters.extend([now(), run_id])
        with self._lock, self.connect() as db:
            db.execute(f"UPDATE sessions SET {', '.join(columns)} WHERE run_id=?", parameters)

    def active(self) -> list[dict[str, Any]]:
        with self.connect() as db:
            rows = db.execute(
                "SELECT run_id FROM sessions WHERE state IN ('starting','running','finalizing')"
            ).fetchall()
        return [self.get(str(row["run_id"])) or {} for row in rows]

    def delete(self, run_id: str) -> None:
        with self._lock, self.connect() as db:
            db.execute("DELETE FROM sessions WHERE run_id=?", (run_id,))

