"""Verified local task archive and restore for the ARTEX task store.

The Go archive uses PostgreSQL compaction and a streamed tar package. This
Python adapter preserves one complete local run without mutating its source.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import sqlite3
import tarfile
import tempfile
from contextlib import closing
from pathlib import Path, PurePosixPath

from tempera.db.tasks import TaskStore
from tempera.evidence.store import EvidenceStore

_FORMAT_VERSION = 1
_MAX_FILES = 10_000
_MAX_BYTES = 512 * 1024 * 1024
_OPTIONAL = ("report.md", "report.json", "defensive-report.json", "scenario.json")


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _hash_file(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def _member_name(name: str) -> bool:
    path = PurePosixPath(name)
    return (not path.is_absolute() and name == path.as_posix()
            and "\\" not in name and all(part not in ("", ".", "..") for part in path.parts)
            and (name in ("tasks.sqlite3", "run.json", *_OPTIONAL)
                 or (len(path.parts) == 4 and path.parts[:2] == ("evidence", "blobs")
                     and len(path.parts[2]) == 2 and path.parts[3].endswith(".bin")
                     and len(path.parts[3]) == 68)))


def _add_bytes(archive: tarfile.TarFile, name: str, data: bytes) -> None:
    info = tarfile.TarInfo(name)
    info.size = len(data)
    info.mode = 0o600
    archive.addfile(info, io.BytesIO(data))


def create_archive(run_dir: Path, output: Path) -> dict:
    """Copy a quiescent local task and its verified filtered evidence."""
    run_dir, output = Path(run_dir).resolve(), Path(output).resolve()
    if not (run_dir / "tasks.sqlite3").is_file() or (run_dir / "tasks.sqlite3").is_symlink():
        raise ValueError("assessment task database not found")
    if output.exists():
        raise ValueError("archive output already exists")
    if run_dir == output or run_dir in output.parents:
        raise ValueError("archive output must be outside the run directory")
    if (run_dir / "run.json").is_symlink():
        raise ValueError("archive inputs must not be symbolic links")
    metadata = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    task_id = metadata.get("task_id")
    if type(task_id) is not int or task_id < 1:
        raise ValueError("invalid assessment run metadata")
    store = TaskStore(run_dir / "tasks.sqlite3", readonly=True)
    with store._connect(write=False) as db:
        task_ids = [row[0] for row in db.execute("SELECT id FROM tasks ORDER BY id")]
    if task_id not in task_ids:
        raise ValueError("archive primary task not found")
    for current_id in task_ids:
        task = store.show(current_id)
        if task["status"] not in ("done", "failed", "timeout", "paused"):
            raise ValueError("pause or finish the task before archive")
        if any(intent["state"] == "running" for intent in task["intents"]):
            raise ValueError("running intents cannot be archived")
        if any(action["status"] == "reserved" for action in task["actions"]):
            raise ValueError("unsettled actions cannot be archived")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="archive-", dir=output.parent) as temporary:
        stage = Path(temporary)
        database = stage / "tasks.sqlite3"
        with closing(sqlite3.connect(run_dir / "tasks.sqlite3")) as source, \
                closing(sqlite3.connect(database)) as target:
            source.backup(target)
        files = {"tasks.sqlite3": database.read_bytes()}
        for name in ("run.json", *_OPTIONAL):
            candidate = run_dir / name
            if candidate.is_file():
                if candidate.is_symlink():
                    raise ValueError("archive inputs must not be symbolic links")
                files[name] = candidate.read_bytes()
        evidence = EvidenceStore(run_dir / "evidence", store)
        with store._connect(write=False) as db:
            digests = [row[0] for row in db.execute(
                "SELECT sha256 FROM evidence_objects ORDER BY sha256")]
        for digest in digests:
            name = f"evidence/blobs/{digest[:2]}/{digest}.bin"
            files[name] = evidence.read(digest)
        if len(files) > _MAX_FILES or sum(map(len, files.values())) > _MAX_BYTES:
            raise ValueError("task archive exceeds local safety limits")
        manifest = {
            "format_version": _FORMAT_VERSION, "task_id": task_id,
            "task_ids": task_ids,
            "files": {name: {"sha256": _digest(data), "size": len(data)}
                      for name, data in sorted(files.items())},
        }
        package = stage / "package.tar.gz"
        with tarfile.open(package, "w:gz") as archive:
            _add_bytes(archive, "manifest.json", json.dumps(
                manifest, ensure_ascii=False, sort_keys=True,
            ).encode("utf-8"))
            for name, data in sorted(files.items()):
                _add_bytes(archive, name, data)
        os.replace(package, output)
    return {"archive": str(output), "task_id": task_id, "task_ids": task_ids,
            "sha256": _hash_file(output), "files": len(files)}


def restore_archive(package: Path, destination: Path) -> dict:
    """Verify every file and database reference before installing a run."""
    package, destination = Path(package).resolve(), Path(destination).resolve()
    if destination.exists():
        raise ValueError("restore destination already exists")
    if not package.is_file() or package.is_symlink():
        raise ValueError("task archive not found")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="restore-", dir=destination.parent) as temporary:
        stage = Path(temporary) / "run"
        stage.mkdir()
        with tarfile.open(package, "r:gz") as archive:
            members = archive.getmembers()
            if not members or len(members) > _MAX_FILES + 1 or members[0].name != "manifest.json":
                raise ValueError("invalid task archive manifest")
            manifest_member = members[0]
            if not manifest_member.isfile() or manifest_member.size > 1024 * 1024:
                raise ValueError("invalid task archive manifest")
            manifest = json.loads(archive.extractfile(manifest_member).read())
            if (not isinstance(manifest, dict) or manifest.get("format_version") != _FORMAT_VERSION
                    or type(manifest.get("task_id")) is not int or manifest["task_id"] < 1
                    or not isinstance(manifest.get("files"), dict)):
                raise ValueError("unsupported task archive manifest")
            expected = manifest["files"]
            if "tasks.sqlite3" not in expected or "run.json" not in expected:
                raise ValueError("task archive is missing required files")
            if any(not _member_name(name) or not isinstance(record, dict)
                   or set(record) != {"sha256", "size"}
                   or type(record["size"]) is not int or record["size"] < 0
                   or not isinstance(record["sha256"], str)
                   for name, record in expected.items()):
                raise ValueError("invalid task archive file manifest")
            seen = set()
            total = 0
            for member in members[1:]:
                name = member.name
                if name in seen or name not in expected or not member.isfile():
                    raise ValueError("unexpected task archive member")
                seen.add(name)
                total += member.size
                if total > _MAX_BYTES or member.size != expected[name]["size"]:
                    raise ValueError("task archive exceeds size or manifest limits")
                data = archive.extractfile(member).read(member.size + 1)
                if len(data) != member.size or _digest(data) != expected[name]["sha256"]:
                    raise ValueError("task archive file integrity check failed")
                target = stage.joinpath(*PurePosixPath(name).parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            if seen != set(expected):
                raise ValueError("task archive member is missing")
        with closing(sqlite3.connect(stage / "tasks.sqlite3")) as db:
            if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("archived task database is corrupt")
            db.execute("PRAGMA foreign_keys=ON")
            if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise ValueError("archived task references are corrupt")
        task_id = manifest["task_id"]
        store = TaskStore(stage / "tasks.sqlite3", readonly=True)
        store.show(task_id)
        with store._connect(write=False) as db:
            task_ids = [row[0] for row in db.execute("SELECT id FROM tasks ORDER BY id")]
        if manifest.get("task_ids", task_ids) != task_ids:
            raise ValueError("archived task inventory does not match database")
        metadata = json.loads((stage / "run.json").read_text(encoding="utf-8"))
        if metadata.get("task_id") != task_id:
            raise ValueError("archived run metadata does not match the task")
        evidence = EvidenceStore(stage / "evidence", store)
        with store._connect(write=False) as db:
            for row in db.execute("SELECT sha256 FROM evidence_objects"):
                evidence.read(row[0])
        os.replace(stage, destination)
    return {"run_dir": str(destination), "task_id": task_id, "task_ids": task_ids,
            "sha256": _hash_file(package), "files": len(expected)}
