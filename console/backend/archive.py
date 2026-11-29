"""Ingest finished exports without giving either producer access to stored evidence."""
import hashlib
import json
import shutil
import tempfile
import os
import re
from pathlib import Path

from fastapi import HTTPException

RUN_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,159}")


def file_path(root, name):
    if not isinstance(name, str) or any(not p or p in (".", "..") or ":" in p or "\\" in p
                                        for p in name.split("/")):
        raise ValueError("invalid artifact path")
    path = root.joinpath(*name.split("/"))
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("artifact outside run")
    return path


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check_native(root, manifest, snapshot, paths):
    hashes = manifest.get("file_hashes")
    if not isinstance(hashes, dict) or not hashes:
        return {**manifest, "integrity_status": "unknown", "completeness": "unknown"}
    pieces = []
    try:
        for name, expected in sorted(hashes.items()):
            fallback = file_path(root, name)
            path = next((p for p in paths.values() if p.name == name), paths.get(name, fallback))
            if not path.is_file() or sha(path) != expected:
                raise ValueError("hash mismatch")
            pieces.append(f"{name}:{expected}")
        if hashlib.sha256("".join(pieces).encode()).hexdigest() != manifest.get("bundle_hash"):
            raise ValueError("bundle mismatch")
        if snapshot and manifest.get("policy_snapshot_ref") not in (None, snapshot.get("policy_hash")):
            raise ValueError("policy mismatch")
    except (OSError, TypeError, ValueError):
        return {**manifest, "integrity_status": "failed"}
    return {**manifest, "integrity_status": "verified"}


def copy_tree(source, target):
    files = {}
    if not source.exists():
        return files
    if source.is_symlink() or not source.is_dir():
        raise ValueError("invalid export directory")
    def fail(error):
        raise error
    for directory, dirs, names in os.walk(source, onerror=fail):
        if any((Path(directory) / d).is_symlink() for d in dirs):
            raise ValueError("linked directory")
        for name in names:
            src = Path(directory) / name
            relative = src.relative_to(source).as_posix()
            dest = file_path(target, relative)
            if src.is_symlink() or not src.is_file():
                raise ValueError("invalid export file")
            dest.parent.mkdir(parents=True, exist_ok=True)
            before = src.stat()
            with src.open("rb") as reader, dest.open("xb") as writer:
                shutil.copyfileobj(reader, writer, 65536)
            if before.st_mtime_ns != src.stat().st_mtime_ns or dest.stat().st_size != before.st_size:
                raise ValueError("source changed during import")
            files[relative] = {"sha256": sha(dest), "bytes": before.st_size}
    return files


def import_run(run_id, agent, gateway, archives):
    if not RUN_ID.fullmatch(run_id):
        raise HTTPException(422, "잘못된 실행 ID")
    final = archives / run_id
    if final.exists():
        raise HTTPException(409, "이미 보관된 실행입니다.")
    with tempfile.TemporaryDirectory(dir=archives, prefix=".import-") as temp:
        stage = Path(temp) / "snapshot"
        stage.mkdir()
        try:
            agent_files = copy_tree(agent / run_id, stage)
            if any(p.partition("/")[0] in {"gateway-export", ".inventory.json"} for p in agent_files):
                raise ValueError("reserved artifact path")
            gw_files = copy_tree(gateway / run_id, stage / "gateway-export")
            if not agent_files and not gw_files:
                raise HTTPException(404, "내보낸 자료가 없습니다.")
            inventory = {"agent": agent_files, "gateway": gw_files}
            (stage / ".inventory.json").write_text(json.dumps(inventory), encoding="utf-8")
            stage.rename(final)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except OSError:
            if final.exists():
                raise HTTPException(409, "이미 보관된 실행입니다.")
            raise
    return inventory


def gateway_status(root, files):
    manifest_path = root / "manifest.json"
    if not manifest_path.is_file():
        return "unknown"
    try:
        if manifest_path.stat().st_size > 4 * 1024 * 1024:
            return "failed"
        manifest = json.loads(manifest_path.read_bytes())
        rows = manifest["files"]
        if not rows or manifest.get("algorithm", "sha256") != "sha256":
            return "failed"
        seen = set()
        for row in rows:
            name = row["path"]
            path = file_path(root, name)
            if (name in seen or path.is_symlink() or files[name]["bytes"] != row["bytes"]
                    or path.stat().st_size != row["bytes"] or sha(path) != row["sha256"]):
                return "failed"
            seen.add(name)
        canonical = json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()
        if manifest.get("file_count", len(rows)) != len(rows) or manifest.get("sha256", hashlib.sha256(canonical).hexdigest()) != hashlib.sha256(canonical).hexdigest():
            return "failed"
        return "verified"
    except (KeyError, ValueError, OSError, TypeError):
        return "failed"


def cache_gateway_export(run_id, evidence, source, root, previous, fetch):
    """Publish one immutable, manifest-bound set of files from the read-only export."""
    dest = root / "gateway-export"
    if previous:
        return previous
    if not isinstance(evidence, dict) or evidence.get("run_id") != run_id:
        return {}
    manifest = evidence.get("manifest")
    if not isinstance(manifest, dict) or not isinstance(manifest.get("files"), list):
        return {}
    if source.is_symlink() or not re.fullmatch(r"[a-f0-9]{64}", str(manifest.get("sha256", ""))):
        raise ValueError("invalid gateway export")
    with tempfile.TemporaryDirectory(dir=root.parent, prefix=".gateway-") as tmp:
        stage = Path(tmp) / "snapshot"
        stage.mkdir()
        entries = {}
        try:
            for claim in manifest["files"]:
                name = claim["path"]
                src = file_path(source, name)
                out = file_path(stage, name)
                if (src.resolve() != src.absolute() or name == "manifest.json" or name in entries
                        or type(claim["bytes"]) is not int or claim["bytes"] < 0):
                    raise ValueError("invalid gateway export")
                out.parent.mkdir(exist_ok=True, parents=True)
                if source.is_dir():
                    if not src.is_file() or src.stat().st_size != claim["bytes"]:
                        raise ValueError("invalid gateway file")
                    shutil.copyfile(src, out)
                else:
                    fetch(run_id, name, out, claim["bytes"])
                entries[name] = {"sha256": claim["sha256"], "bytes": claim["bytes"]}
            index = stage / "manifest.json"
            index.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
            if gateway_status(stage, entries) != "verified":
                raise ValueError("gateway hashes do not match")
            entries["manifest.json"] = {"sha256": sha(index), "bytes": index.stat().st_size}
        except (KeyError, OSError, TypeError, ValueError) as exc:
            raise ValueError("gateway export does not match sealed manifest") from exc
        if dest.is_dir():
            if any(dest.iterdir()):
                if (dest / "manifest.json").is_file() and sha(dest / "manifest.json") == entries["manifest.json"]["sha256"] and gateway_status(dest, entries) == "verified":
                    return entries
                raise ValueError("unindexed gateway export differs from sealed manifest")
            dest.rmdir()
        stage.rename(dest)
        return entries
