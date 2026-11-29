"""A task seed and its observed evidence are the source of truth for linked assets."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from . import vm_store
from .paths import local_database
from .report import build_report

_TASKS = """CREATE TABLE IF NOT EXISTS recon_task(
    task_id TEXT PRIMARY KEY, seed_key TEXT NOT NULL, seed_original TEXT NOT NULL)"""
_ROWS = """CREATE TABLE IF NOT EXISTS recon_dns(
    task_id TEXT NOT NULL REFERENCES recon_task(task_id), source_id TEXT NOT NULL,
    record_id TEXT NOT NULL, ip TEXT NOT NULL, domain TEXT NOT NULL, domain_key TEXT NOT NULL,
    observed_at TEXT NOT NULL, imported_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    PRIMARY KEY (task_id, source_id, record_id))"""
_SCAN_ROWS = """CREATE TABLE IF NOT EXISTS recon_scan_observation(
    task_id TEXT NOT NULL REFERENCES recon_task(task_id), source_id TEXT NOT NULL,
    record_id TEXT NOT NULL, kind TEXT NOT NULL, value TEXT NOT NULL,
    details TEXT NOT NULL, observed_at TEXT NOT NULL,
    PRIMARY KEY (task_id, source_id, record_id))"""
_SCAN_RUNS = """CREATE TABLE IF NOT EXISTS recon_scan_run(
    run_number INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id TEXT NOT NULL REFERENCES recon_task(task_id),
    source_id TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    completed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    UNIQUE(task_id, source_id))"""


def _has_table(conn, name):
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone() is not None


def _snapshot(conn, task_id):
    task = conn.execute(
        "SELECT seed_key, seed_original FROM recon_task WHERE task_id=?", (task_id,)
    ).fetchone()
    if task is None:
        raise KeyError(task_id)
    vm = vm_store.vm_task(conn, task_id)
    if vm is not None:
        return vm_store.project(conn, task_id, *vm)
    rows = conn.execute(
        "SELECT * FROM recon_dns WHERE task_id=? ORDER BY source_id, record_id",
        (task_id,),
    ).fetchall() if _has_table(conn, "recon_dns") else []
    all_scan_rows = conn.execute(
        "SELECT * FROM recon_scan_observation WHERE task_id=? ORDER BY source_id, record_id",
        (task_id,),
    ).fetchall() if _has_table(conn, "recon_scan_observation") else []
    runs = conn.execute(
        "SELECT run_number, source_id, observed_at FROM recon_scan_run "
        "WHERE task_id=? ORDER BY run_number", (task_id,),
    ).fetchall() if _has_table(conn, "recon_scan_run") else []
    if runs:
        latest_source = runs[-1]["source_id"]
        run_number = runs[-1]["run_number"]
        observed_at = runs[-1]["observed_at"]
    elif all_scan_rows:
        latest = max(all_scan_rows, key=lambda row: (row["observed_at"], row["source_id"]))
        latest_source = latest["source_id"]
        run_number = 1
        observed_at = latest["observed_at"]
    else:
        latest_source = None
    scan_sources = {row["source_id"] for row in all_scan_rows}
    rows = [
        row for row in rows
        if row["source_id"] not in scan_sources or row["source_id"] == latest_source
    ]
    scan_rows = [row for row in all_scan_rows if row["source_id"] == latest_source]
    scan_meta = (
        {"source_id": latest_source, "run_number": run_number,
         "runs": len(runs) if runs else len(scan_sources), "observed_at": observed_at}
        if latest_source else None
    )
    return build_report(task_id, *task, rows, scan_rows=scan_rows, scan_meta=scan_meta)


def pre_assessment_report(database: str | Path, *, task_id: str) -> dict:
    """Rebuild a task report from an existing SQLite store, opened read-only."""
    uri = local_database(database).as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("BEGIN")
        return _snapshot(conn, task_id)


def persist_vm(database, task_id, submission, propose_scope):
    with closing(sqlite3.connect(database)) as conn, conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(_TASKS)
        vm_store.attach(conn, task_id, submission, propose_scope)
        return _snapshot(conn, task_id)


def persist(database, task_id, seed_key, seed_original, rows):
    with closing(sqlite3.connect(database)) as conn, conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(_TASKS)
        conn.execute(_ROWS)
        conn.execute(
            "INSERT INTO recon_task VALUES(?,?,?) ON CONFLICT(task_id) DO NOTHING",
            (task_id, seed_key, seed_original),
        )
        existing = conn.execute(
            "SELECT seed_key FROM recon_task WHERE task_id=?", (task_id,)
        ).fetchone()
        if vm_store.vm_task(conn, task_id) is not None or existing[0] != seed_key:
            raise ValueError("task seed conflict")
        for row in rows:
            identity = task_id, row["source_id"], row["record_id"]
            values = row["ip"], row["domain"], row["domain_key"], row["observed_at"]
            old = conn.execute(
                "SELECT ip, domain, domain_key, observed_at FROM recon_dns "
                "WHERE task_id=? AND source_id=? AND record_id=?",
                identity,
            ).fetchone()
            if old is None:
                conn.execute(
                    "INSERT INTO recon_dns(task_id,source_id,record_id,ip,domain,domain_key,observed_at) "
                    "VALUES(?,?,?,?,?,?,?)",
                    identity + values,
                )
            elif tuple(old) != values:
                raise ValueError(f"source record conflict: {identity!r}")
        return _snapshot(conn, task_id)


def persist_scan(database, task_id, seed_key, seed_original, source_id, observations):
    """Commit a finished one-IP scan and its forward-confirmed DNS edges atomically."""
    with closing(sqlite3.connect(database)) as conn, conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("BEGIN IMMEDIATE")
        for statement in (_TASKS, _ROWS, _SCAN_ROWS, _SCAN_RUNS):
            conn.execute(statement)
        conn.execute(
            "INSERT INTO recon_task VALUES(?,?,?) ON CONFLICT(task_id) DO NOTHING",
            (task_id, seed_key, seed_original),
        )
        existing = conn.execute(
            "SELECT seed_key FROM recon_task WHERE task_id=?", (task_id,)
        ).fetchone()
        if vm_store.vm_task(conn, task_id) is not None or existing[0] != seed_key:
            raise ValueError("task seed conflict")
        conn.execute(
            "INSERT INTO recon_scan_run(task_id,source_id,observed_at) VALUES(?,?,?)",
            (task_id, source_id, observations[0]["observed_at"]),
        )
        for row in observations:
            conn.execute(
                "INSERT INTO recon_scan_observation VALUES(?,?,?,?,?,?,?)",
                (task_id, source_id, row["record_id"], row["kind"], row["value"],
                 json.dumps(row["details"], sort_keys=True), row["observed_at"]),
            )
            if row["kind"] == "dns_address":
                conn.execute(
                    "INSERT INTO recon_dns(task_id,source_id,record_id,ip,domain,domain_key,observed_at) "
                    "VALUES(?,?,?,?,?,?,?)",
                    (task_id, source_id, row["record_id"], seed_key,
                     row["value"], row["value"], row["observed_at"]),
                )
        return _snapshot(conn, task_id)
