"""Gateway-owned receipts for offline Agent processes, stored on its observations volume."""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

from fastapi import HTTPException


def now():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def database(exports):
    with closing(sqlite3.connect(exports / "defense-replays.sqlite3")) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE IF NOT EXISTS replays (
            run_id TEXT PRIMARY KEY, started_at TEXT NOT NULL, finished_at TEXT,
            inputs TEXT NOT NULL, status TEXT NOT NULL, exit_code INTEGER, result TEXT, detail TEXT
        )""")
        yield db


def recover(exports):
    if (exports / "defense-replays.sqlite3").is_file():
        with database(exports) as db:
            db.execute("""UPDATE replays SET status='interrupted', finished_at=?,
                       detail='Gateway restarted before recording process completion'
                       WHERE status='running'""", (now(),))


def recent(exports):
    with database(exports) as db:
        return [dict(row) for row in db.execute("""SELECT run_id, started_at, finished_at, status
            FROM replays ORDER BY started_at DESC LIMIT 50""")]


def receipt(exports, run_id):
    with database(exports) as db:
        row = db.execute("SELECT * FROM replays WHERE run_id=?", (run_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Unknown defense replay")
    return {**dict(row), "inputs": json.loads(row["inputs"]),
            "result": json.loads(row["result"]) if row["result"] else None}


def execute(exports, run_id, body):
    inputs = body.model_dump()
    sources = {}
    for field, value in inputs.items():
        data = value.encode("utf-8")
        sources[field] = {"sha256": hashlib.sha256(data).hexdigest(), "byte_length": len(data)}
    hashes = json.dumps(sources, sort_keys=True)
    with database(exports) as db:
        db.execute("BEGIN IMMEDIATE")
        previous = db.execute("SELECT inputs FROM replays WHERE run_id=?", (run_id,)).fetchone()
        if previous and previous["inputs"] != hashes:
            raise HTTPException(409, "Run ID already belongs to different inputs")
        if not previous:
            if db.execute("SELECT count(*) FROM replays WHERE status='running'").fetchone()[0] >= 4:
                raise HTTPException(429, "Offline evaluators are busy")
            db.execute("""INSERT INTO replays (run_id, started_at, inputs, status)
                          VALUES (?, ?, ?, 'running')""", (run_id, now(), hashes))
    if previous:
        return receipt(exports, run_id)

    status, detail, code, result = "failed", "Offline Agent process failed", None, None
    try:
        observer_root = Path(__file__).resolve().parents[1]
        source = Path(__file__).resolve().parents[4] / "packages/tempera-agent/src"
        paths = [observer_root] + ([source] if source.is_dir() else [])
        # Keep only interpreter/runtime path variables.  Passing a completely
        # empty environment disables Python's user-site discovery on Windows,
        # making installed gateway dependencies unavailable to the child.
        env = {
            key: os.environ[key]
            for key in (
                "APPDATA", "HOME", "LOCALAPPDATA", "PATH", "PYTHONHOME", "PYTHONUSERBASE",
                "TEMP", "TMP", "USERPROFILE", "VIRTUAL_ENV",
            )
            if key in os.environ
        }
        env["PYTHONPATH"] = os.pathsep.join(map(str, paths))
        env["PYTHONUTF8"] = "1"
        child = subprocess.run([sys.executable, "-B", "-m", "tempera_gateway.defense_worker"],
                               cwd=observer_root, env=env, input=json.dumps(inputs).encode(),
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               timeout=30, check=False)
        code = child.returncode
        if code == 2:
            detail = json.loads(child.stdout)["detail"]
            status = "rejected"
        elif code == 0:
            report = json.loads(child.stdout)
            if report["sources"] == sources and report["status"] == "done":
                status, detail, result = "completed", None, json.dumps(report)
            else:
                detail = "Agent result did not match the submitted inputs"
    except subprocess.TimeoutExpired:
        detail = "Offline Agent timed out"
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        pass
    with database(exports) as db:
        db.execute("""UPDATE replays SET status=?, finished_at=?, exit_code=?, result=?, detail=?
                      WHERE run_id=?""", (status, now(), code, result, detail, run_id))
    return receipt(exports, run_id)
