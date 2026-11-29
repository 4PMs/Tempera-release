"""Queued domain DNS enrichment for task-linked ARTEX assets.

DNS observations add asset lineage but never expand the task's action scope.
HTTP enrichment remains behind the preserved action boundary.
"""
from __future__ import annotations

import socket
import time
from ipaddress import ip_address
from pathlib import Path

from tempera.agent.runner import load_assessment_config_ref
from tempera.db.tasks import TaskStore


def _resolve(host: str) -> list[str]:
    return [item[4][0] for item in socket.getaddrinfo(host, None,
                                                       type=socket.SOCK_STREAM)]


def enrich_domain(run_dir: Path, asset_id: int, *, resolver=None) -> dict:
    if type(asset_id) is not int or asset_id < 1:
        raise ValueError("domain asset ID must be positive")
    run_dir = Path(run_dir)
    task_id = load_assessment_config_ref(run_dir)["task_id"]
    store = TaskStore(run_dir / "tasks.sqlite3")
    with store._connect() as db:
        asset = db.execute("SELECT a.kind,a.asset_key FROM assets a JOIN task_asset_links l "
                           "ON l.asset_id=a.id WHERE a.id=? AND l.task_id=?",
                           (asset_id, task_id)).fetchone()
        if asset is None or asset["kind"] not in ("root_domain", "subdomain"):
            raise ValueError("domain asset is not linked to this task")
        job = db.execute("SELECT id,state,lease_until FROM asset_enrichment_jobs WHERE task_id=? "
                         "AND asset_id=? AND kind='dns'", (task_id, asset_id)).fetchone()
        if job is None:
            db.execute("INSERT INTO asset_enrichment_jobs(task_id,asset_id,kind) "
                       "VALUES(?,?,'dns')", (task_id, asset_id))
            job = db.execute("SELECT id,state,lease_until FROM asset_enrichment_jobs WHERE task_id=? "
                             "AND asset_id=? AND kind='dns'", (task_id, asset_id)).fetchone()
        if job["state"] == "done":
            return {"task_id": task_id, "asset_id": asset_id, "state": "done",
                    "created_ip_assets": []}
        if job["state"] == "running" and (job["lease_until"] is None
                                          or job["lease_until"] > time.time()):
            raise ValueError("DNS enrichment is already running")
        db.execute("UPDATE asset_enrichment_jobs SET state='running',attempts=attempts+1,"
                   "lease_until=? WHERE id=?", (time.time() + 60, job["id"]))
        host = asset["asset_key"]
    try:
        resolved = (resolver or _resolve)(host)
        if not isinstance(resolved, (list, tuple)) or len(resolved) > 64:
            raise ValueError("DNS resolver returned too many addresses")
        addresses = sorted({str(ip_address(item)) for item in resolved})
        if len(addresses) > 16:
            raise ValueError("DNS address limit exceeded")
    except Exception:  # noqa: BLE001 - resolver failure must not persist raw host errors.
        with store._connect() as db:
            db.execute("UPDATE asset_enrichment_jobs SET state='retry',lease_until=NULL "
                       "WHERE id=?", (job["id"],))
        raise ValueError("DNS enrichment failed") from None
    with store._connect() as db:
        created = []
        for address in addresses:
            db.execute("INSERT OR IGNORE INTO assets(kind,asset_key) VALUES('ip',?)", (address,))
            ip_id = db.execute("SELECT id FROM assets WHERE kind='ip' AND asset_key=?",
                               (address,)).fetchone()[0]
            db.execute("INSERT OR IGNORE INTO task_asset_links"
                       "(task_id,asset_id,source,source_summary,source_node_id) "
                       "VALUES(?,?,'enrich-dns',?,NULL)", (task_id, ip_id, host))
            db.execute("INSERT OR IGNORE INTO asset_edges"
                       "(source_asset_id,target_asset_id,relation,task_id) "
                       "VALUES(?,?,'resolves',?)", (asset_id, ip_id, task_id))
            created.append({"id": ip_id, "ip": address})
        db.execute("UPDATE asset_enrichment_jobs SET state='done',lease_until=NULL,"
                   "finished_at=CURRENT_TIMESTAMP "
                   "WHERE id=?", (job["id"],))
    return {"task_id": task_id, "asset_id": asset_id, "state": "done",
            "created_ip_assets": created}


def list_jobs(run_dir: Path) -> list[dict]:
    store = TaskStore(Path(run_dir) / "tasks.sqlite3", readonly=True)
    with store._connect(write=False) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                          "AND name='asset_enrichment_jobs'").fetchone():
            return []
        return [dict(row) for row in db.execute(
            "SELECT * FROM asset_enrichment_jobs ORDER BY id")]


def run_due_enrichment(run_dir: Path, *, resolver=None, limit: int = 20) -> dict:
    """Process queued DNS jobs; a later run may reclaim an expired worker lease."""
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("DNS enrichment limit must be 1 to 100")
    store = TaskStore(Path(run_dir) / "tasks.sqlite3", readonly=True)
    with store._connect(write=False) as db:
        rows = [dict(row) for row in db.execute(
            "SELECT id,asset_id FROM asset_enrichment_jobs WHERE kind='dns' "
            "AND (state IN ('pending','retry') OR "
            "state='running' AND lease_until IS NOT NULL AND lease_until<=?) "
            "ORDER BY id LIMIT ?", (time.time(), limit))]
    results = []
    for row in rows:
        try:
            result = enrich_domain(run_dir, row["asset_id"], resolver=resolver)
            results.append({"job_id": row["id"], "state": result["state"]})
        except ValueError:
            results.append({"job_id": row["id"], "state": "retry"})
    return {"jobs": results}
