"""A persistent copy of every Run summary, so a list screen does not re-read each Run's evidence files.

Rebuilding a summary opens up to five files per Run. The index keeps the result next to the file stamps it was built from:
a Run that has finished and whose folder has not changed since is answered from here without opening anything, also after
a restart. It is a cache, never a source of truth: deleting `run_index.db` only makes the next listing slower once.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path

from console.backend.persistence import db
from console.contracts.models import RunSummary

# A Run in one of these states no longer writes to its folder.
TERMINAL_STATES = frozenset({"completed", "failed", "stopped", "interrupted"})


class RunIndex:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        connection = db.connect(self.path)
        try:
            with connection:
                connection.execute(
                    "CREATE TABLE IF NOT EXISTS run_index ("
                    "run_id TEXT PRIMARY KEY, dir_mtime_ns INTEGER NOT NULL, stamp TEXT NOT NULL, terminal INTEGER NOT NULL, "
                    "scenario TEXT, started_at TEXT, summary_json TEXT NOT NULL)"
                )
                connection.execute("CREATE INDEX IF NOT EXISTS run_index_scenario ON run_index(scenario, started_at DESC)")
                connection.execute("CREATE INDEX IF NOT EXISTS run_index_started_at ON run_index(started_at DESC)")
        finally:
            connection.close()

    def get(self, run_id: str) -> tuple[int, list, bool, RunSummary] | None:
        """(folder mtime, file stamps, finished, summary) as last indexed, or None."""
        connection = db.connect(self.path)
        try:
            row = connection.execute(
                "SELECT dir_mtime_ns, stamp, terminal, summary_json FROM run_index WHERE run_id = ?", (run_id,)
            ).fetchone()
        finally:
            connection.close()
        if row is None:
            return None
        try:
            summary = RunSummary.model_validate_json(row[3])
            if "attempted_actions" not in summary.model_fields_set:
                return None
            return row[0], json.loads(row[1]), bool(row[2]), summary
        except ValueError:  # a row written by an older schema: rebuild it
            return None

    def put(self, run_id: str, dir_mtime_ns: int, stamp: list, summary: RunSummary) -> None:
        with self._lock:
            connection = db.connect(self.path)
            try:
                with connection:
                    connection.execute(
                        "INSERT OR REPLACE INTO run_index(run_id, dir_mtime_ns, stamp, terminal, scenario, started_at, summary_json) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (run_id, dir_mtime_ns, json.dumps(stamp), int(summary.status in TERMINAL_STATES), summary.scenario, summary.started_at, summary.model_dump_json()),
                    )
            finally:
                connection.close()

    def prune(self, existing: set[str]) -> int:
        """Forget Runs whose folder is gone (deleted by hand or by retention). Returns how many rows went."""
        with self._lock:
            connection = db.connect(self.path)
            try:
                with connection:
                    stale = [row[0] for row in connection.execute("SELECT run_id FROM run_index") if row[0] not in existing]
                    connection.executemany("DELETE FROM run_index WHERE run_id = ?", [(run_id,) for run_id in stale])
            finally:
                connection.close()
        return len(stale)

    def count(self) -> int:
        connection = db.connect(self.path)
        try:
            return connection.execute("SELECT COUNT(*) FROM run_index").fetchone()[0]
        finally:
            connection.close()

    def list_summaries(self, scenario: str | None = None, limit: int = 200, offset: int = 0) -> list[tuple[str, RunSummary]]:
        """Read summaries directly from the index, ordered newest first."""
        connection = db.connect(self.path)
        try:
            if scenario:
                query = "SELECT run_id, summary_json FROM run_index WHERE scenario = ? ORDER BY started_at DESC LIMIT ? OFFSET ?"
                rows = connection.execute(query, (scenario, limit, offset)).fetchall()
            else:
                query = "SELECT run_id, summary_json FROM run_index ORDER BY started_at DESC LIMIT ? OFFSET ?"
                rows = connection.execute(query, (limit, offset)).fetchall()
        finally:
            connection.close()

        results = []
        for run_id, summary_json in rows:
            try:
                results.append((run_id, RunSummary.model_validate_json(summary_json)))
            except ValueError:
                pass
        return results
