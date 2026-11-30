"""Ingest finished exports without giving either producer access to stored evidence."""
import hashlib
import json
import shutil
import tempfile
import os
import re
from pathlib import Path

from fastapi import HTTPException

from console.backend.runs import agent_history

RUN_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,159}")
AGENT_SOURCE_DIRS = {"tempera_agent", "tempera_recon"}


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


def run_folders(root):
    if root.is_dir() and not root.is_symlink():
        yield from (p for p in root.iterdir() if RUN_ID.fullmatch(p.name) and not p.is_symlink() and p.is_dir())


def ready_agent_export(folder):
    value = agent_history.report(folder)
    if value is None:
        return False
    return value["source"].startswith("scenario") or value["source"] in agent_history.published_files(folder)


def agent_run_ids(legacy, native):
    names = {p.name for p in run_folders(legacy) if p.name not in AGENT_SOURCE_DIRS}
    names.update(p.name for p in run_folders(native) if ready_agent_export(p))
    return names


def gateway_run_ids(root):
    for folder in run_folders(root):
        if folder.name == "exports":
            # Older exports may themselves have the run ID "exports".
            legacy_run = (folder / "manifest.json").is_file()
            yield from (p.name for p in run_folders(folder) if not legacy_run or (p / "manifest.json").is_file())
            if legacy_run:
                yield folder.name
        else:
            yield folder.name


def gateway_source(root, run_id):
    group = root / "exports"
    if group.is_symlink():
        return root / run_id
    nested = group / run_id
    legacy_run = (group / "manifest.json").is_file()
    if nested.is_symlink() or (nested.is_dir() and (not legacy_run or (nested / "manifest.json").is_file())):
        return nested
    if run_id == "exports" and not legacy_run:
        return nested
    return root / run_id


def export_paths(source):
    def fail(error):
        raise error
    for directory, dirs, names in os.walk(source, onerror=fail):
        if any((Path(directory) / d).is_symlink() for d in dirs):
            raise ValueError("linked directory")
        for name in names:
            yield (Path(directory) / name).relative_to(source).as_posix()


def legacy_manifest_paths(source, target):
    # Snapshot the original manifest before using its entries to select files from this shared folder.
    if (source / "manifest.json").stat().st_size > 4 * 1024 * 1024:
        raise ValueError("invalid Gateway manifest size")
    yield "manifest.json"
    manifest = json.loads((target / "manifest.json").read_bytes())
    if not isinstance(manifest, dict) or not isinstance(manifest.get("files"), list):
        raise ValueError("invalid Gateway manifest")
    for entry in manifest["files"]:
        if not isinstance(entry, dict):
            raise ValueError("invalid Gateway manifest entry")
        yield entry.get("path")


def copy_tree(source, target, *, manifest_only=False):
    files = {}
    if source.is_symlink():
        raise ValueError("linked export directory")
    if not source.exists():
        return files
    if not source.is_dir():
        raise ValueError("invalid export directory")
    paths = legacy_manifest_paths(source, target) if manifest_only else export_paths(source)
    for relative in paths:
        src = file_path(source, relative)
        dest = file_path(target, relative)
        if relative in files or src.resolve() != src.absolute() or not src.is_file():
            raise ValueError("invalid export file")
        dest.parent.mkdir(parents=True, exist_ok=True)
        before = src.stat()
        with src.open("rb") as reader, dest.open("xb") as writer:
            shutil.copyfileobj(reader, writer, 65536)
        if before.st_mtime_ns != src.stat().st_mtime_ns or dest.stat().st_size != before.st_size:
            raise ValueError("source changed during import")
        files[relative] = {"sha256": sha(dest), "bytes": before.st_size}
    return files


def import_run(run_id, agent, gateway, archives, native=None):
    if not RUN_ID.fullmatch(run_id):
        raise HTTPException(422, "잘못된 실행 ID")
    final = archives / run_id
    if final.exists():
        raise HTTPException(409, "이미 보관된 실행입니다.")
    legacy = agent / run_id
    use_legacy = run_id not in AGENT_SOURCE_DIRS and legacy.exists()
    local = native / run_id if native is not None else None
    use_native = local is not None and not native.is_symlink() and not local.is_symlink() and local.is_dir()
    if use_legacy and use_native:
        raise HTTPException(409, "두 Agent 기록 폴더에 같은 실행 ID가 있습니다.")
    with tempfile.TemporaryDirectory(dir=archives, prefix=".import-") as temp:
        stage = Path(temp) / "snapshot"
        stage.mkdir()
        try:
            agent_files = {}
            if use_native:
                if not ready_agent_export(local):
                    raise HTTPException(409, "완료된 Agent 보고서를 기다리고 있습니다.")
                agent_files = copy_tree(local, stage)
                refs = agent_history.published_files(stage)
                if (not ready_agent_export(stage)
                        or any(agent_files[name]["sha256"] != digest for name, digest in refs.items() if name in agent_files)
                        or sha(local / "run.json") != agent_files["run.json"]["sha256"]):
                    raise ValueError("Agent report changed during import")
            elif use_legacy:
                agent_files = copy_tree(legacy, stage)
            if any(p.partition("/")[0] in {"gateway-export", ".inventory.json"} for p in agent_files):
                raise ValueError("reserved artifact path")
            source = gateway_source(gateway, run_id)
            gw_files = copy_tree(source, stage / "gateway-export", manifest_only=source == gateway / "exports")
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
