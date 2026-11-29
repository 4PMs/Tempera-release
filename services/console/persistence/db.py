"""One way to open a SQLite file, so every store gets the same concurrency settings.

WAL lets readers run while a writer commits (the default journal blocks them: "database is locked").
`busy_timeout` makes a writer wait for another writer instead of failing at once.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

BUSY_TIMEOUT_SECONDS = 30


def connect(path: Path | str) -> sqlite3.Connection:
    connection = sqlite3.connect(path, timeout=BUSY_TIMEOUT_SECONDS)
    connection.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_SECONDS * 1000}")
    connection.execute("PRAGMA foreign_keys = ON")
    # journal_mode is stored in the file, so this is a no-op after the first call; NORMAL is safe under WAL.
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA synchronous = NORMAL")
    return connection


def maintain(path: Path | str) -> dict:
    """Fold the WAL back into the main file and refresh planner statistics. Cheap enough to run daily."""
    connection = connect(path)
    try:
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        connection.execute("PRAGMA optimize")
    finally:
        connection.close()
    return {"path": str(path), "bytes": Path(path).stat().st_size}


def vacuum(path: Path | str) -> dict:
    """Return free pages to the filesystem. Rewrites the file and takes an exclusive lock: run it off-hours."""
    before = Path(path).stat().st_size
    connection = connect(path)
    try:
        connection.execute("VACUUM")
    finally:
        connection.close()
    return {"path": str(path), "bytes_before": before, "bytes_after": Path(path).stat().st_size}
