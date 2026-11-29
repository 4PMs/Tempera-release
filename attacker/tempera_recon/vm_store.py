"""Immutable collector snapshots; task-local links and proposals (never grants)."""

import hashlib
import json

from .report import build_vm_report

_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS recon_vm_source(
        source_id TEXT PRIMARY KEY, vm_id TEXT NOT NULL, digest TEXT NOT NULL,
        complete_kinds TEXT NOT NULL, imported_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS recon_vm_task(
        task_id TEXT PRIMARY KEY REFERENCES recon_task(task_id),
        source_id TEXT NOT NULL REFERENCES recon_vm_source(source_id),
        propose_scope INTEGER NOT NULL CHECK(propose_scope IN (0,1)))""",
    # Each source names exactly one VM, so these typed keys are its containment edges.
    """CREATE TABLE IF NOT EXISTS recon_vm_member(
        source_id TEXT NOT NULL REFERENCES recon_vm_source(source_id),
        kind TEXT NOT NULL, identifier TEXT NOT NULL,
        PRIMARY KEY(source_id, kind, identifier))""",
    """CREATE TABLE IF NOT EXISTS recon_vm_observation(
        source_id TEXT NOT NULL, record_id TEXT NOT NULL, kind TEXT NOT NULL,
        identifier TEXT NOT NULL, observed_at TEXT,
        PRIMARY KEY(source_id, record_id), FOREIGN KEY(source_id, kind, identifier)
        REFERENCES recon_vm_member(source_id, kind, identifier))""",
)


def vm_task(conn, task_id):
    # Legacy DNS databases can be read without a schema migration.
    if conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='recon_vm_task'"
    ).fetchone():
        return conn.execute(
            "SELECT source_id, propose_scope FROM recon_vm_task WHERE task_id=?",
            (task_id,),
        ).fetchone()
    return None


def attach(conn, task_id, submission, propose_scope):
    for statement in _SCHEMA:
        conn.execute(statement)
    if not any(
        column[1] == "imported_at"
        for column in conn.execute("PRAGMA table_info(recon_vm_source)")
    ):
        # Early stores did not record this event. Leave historical times unknown.
        conn.execute("ALTER TABLE recon_vm_source ADD COLUMN imported_at TEXT")
    source, vm = submission["source_id"], submission["vm_id"]
    digest = hashlib.sha256(
        json.dumps(submission, sort_keys=True, separators=(",", ":")).encode("ascii")
    ).hexdigest()
    previous = conn.execute(
        "SELECT digest FROM recon_vm_source WHERE source_id=?", (source,)
    ).fetchone()
    if previous is None:
        conn.execute(
            """INSERT INTO recon_vm_source(source_id,vm_id,digest,complete_kinds,imported_at)
                      VALUES(?,?,?,?,strftime('%Y-%m-%dT%H:%M:%fZ','now'))""",
            (source, vm, digest, json.dumps(submission["complete_kinds"])),
        )
        rows = submission["records"]
        conn.executemany(
            "INSERT INTO recon_vm_member VALUES(?,?,?)",
            {(source, r["kind"], r["identifier"]) for r in rows},
        )
        conn.executemany(
            "INSERT INTO recon_vm_observation VALUES(?,?,?,?,?)",
            (
                (source, r["record_id"], r["kind"], r["identifier"], r["observed_at"])
                for r in rows
            ),
        )
    elif previous[0] != digest:
        raise ValueError(
            "source snapshot conflict: a new submission requires a new source ID"
        )

    if (
        conn.execute("SELECT 1 FROM recon_task WHERE task_id=?", (task_id,)).fetchone()
        is None
    ):
        conn.execute("INSERT INTO recon_task VALUES(?,?,?)", (task_id, vm, vm))
        conn.execute(
            "INSERT INTO recon_vm_task VALUES(?,?,?)", (task_id, source, propose_scope)
        )
    else:
        pinned = vm_task(conn, task_id)
        if pinned is None or pinned[0] != source:
            raise ValueError(
                "task snapshot conflict: use a separate task for follow-up"
            )
        if propose_scope and not pinned[1]:
            conn.execute(
                "UPDATE recon_vm_task SET propose_scope=1 WHERE task_id=?", (task_id,)
            )


def project(conn, task_id, source, propose_scope):
    vm, complete = conn.execute(
        "SELECT vm_id, complete_kinds FROM recon_vm_source WHERE source_id=?", (source,)
    ).fetchone()
    observations = conn.execute(
        """SELECT record_id, kind, identifier, observed_at
        FROM recon_vm_observation WHERE source_id=? ORDER BY kind, identifier, record_id""",
        (source,),
    )
    return build_vm_report(
        task_id, source, vm, json.loads(complete), observations, propose_scope
    )
