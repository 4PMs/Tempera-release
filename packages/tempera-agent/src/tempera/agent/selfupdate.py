"""Verify and stage an offline Python release wheel.

Adapted from ARTEX selfupdate/stage.go: checksum verification precedes archive
inspection and atomic staging. Wheel slot activation and rollback are included;
service installation and restart are separate deployment operations.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

_MAX_WHEEL = 128 * 1024 * 1024
_MAX_UNPACKED = 512 * 1024 * 1024
_MAX_FILES = 10_000
_PACKAGE_ROOTS = {"tempera", "tempera_defense", "tempera_agent_cli"}


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _expected(sums: Path, name: str) -> str:
    if sums.stat().st_size > 1024 * 1024:
        raise ValueError("SHA256SUMS exceeds limit")
    matches = []
    for line in sums.read_text(encoding="utf-8").splitlines():
        match = re.fullmatch(r"([0-9a-fA-F]{64})\s+\*?([^/\\]+)", line.strip())
        if match and match.group(2) == name:
            matches.append(match.group(1).lower())
    if len(matches) != 1:
        raise ValueError("release checksum entry is missing or duplicated")
    return matches[0]


def stage_update(wheel: Path, sums: Path, stage_dir: Path) -> dict:
    wheel, sums, stage_dir = Path(wheel).resolve(), Path(sums).resolve(), Path(stage_dir).resolve()
    if not wheel.is_file() or wheel.is_symlink() or wheel.suffix != ".whl":
        raise ValueError("release wheel is invalid")
    if not sums.is_file() or sums.is_symlink():
        raise ValueError("SHA256SUMS is required")
    if stage_dir.exists():
        raise ValueError("update stage already exists")
    if wheel.stat().st_size > _MAX_WHEEL:
        raise ValueError("release wheel exceeds size limit")
    digest = _sha(wheel)
    if digest != _expected(sums, wheel.name):
        raise ValueError("release checksum mismatch")
    roots = set()
    total = 0
    with zipfile.ZipFile(wheel) as archive:
        entries = archive.infolist()
        if not entries or len(entries) > _MAX_FILES:
            raise ValueError("release wheel file count is invalid")
        seen = set()
        for entry in entries:
            name = entry.filename
            path = PurePosixPath(name)
            normalized = name[:-1] if entry.is_dir() and name.endswith("/") else name
            if (path.is_absolute() or "\\" in name or normalized != path.as_posix()
                    or any(part in ("", ".", "..") for part in path.parts)
                    or name in seen or stat.S_ISLNK(entry.external_attr >> 16)):
                raise ValueError("release wheel contains an unsafe path")
            seen.add(name)
            if not entry.is_dir():
                total += entry.file_size
                if total > _MAX_UNPACKED or entry.file_size > _MAX_WHEEL:
                    raise ValueError("release wheel expands beyond size limit")
                if path.parts[0] in _PACKAGE_ROOTS:
                    roots.add(path.parts[0])
        if roots != _PACKAGE_ROOTS or not any(
                name.endswith(".dist-info/WHEEL") for name in seen):
            raise ValueError("release wheel lacks required packages or metadata")
    stage_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="stage-update-", dir=stage_dir.parent) as temporary:
        staged = Path(temporary) / "release"
        staged.mkdir()
        destination = staged / wheel.name
        shutil.copyfile(wheel, destination)
        if _sha(destination) != digest:
            raise ValueError("staged release checksum mismatch")
        (staged / "sha256.txt").write_text(digest + "\n", encoding="ascii")
        os.replace(staged, stage_dir)
    return {"stage_dir": str(stage_dir), "wheel": wheel.name, "sha256": digest,
            "state": "staged"}


def _deployment_paths(directory: Path) -> tuple[Path, Path, Path]:
    directory = Path(directory).resolve()
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError("deployment directory is missing or symbolic")
    current = directory / "current.whl"
    previous = directory / "previous.whl"
    marker = directory / "upgrade.json"
    if any(path.is_symlink() for path in (current, previous, marker)):
        raise ValueError("deployment slot cannot be symbolic")
    return current, previous, marker


def _write_marker(marker: Path, state: dict) -> None:
    staged = marker.with_suffix(".part")
    if staged.exists() or staged.is_symlink():
        raise ValueError("update marker stage already exists")
    try:
        staged.write_text(json.dumps(state, sort_keys=True), encoding="utf-8")
        os.replace(staged, marker)
    finally:
        staged.unlink(missing_ok=True)


def activate_update(stage_dir: Path, deployment_dir: Path) -> dict:
    """Swap a verified wheel slot; caller must install/restart the service separately."""
    stage_dir = Path(stage_dir).resolve()
    current, previous, marker = _deployment_paths(deployment_dir)
    if current.exists() and not current.is_file():
        raise ValueError("current deployment slot is not a wheel file")
    if marker.exists() or previous.exists():
        raise ValueError("another update is awaiting confirmation")
    wheels = list(stage_dir.glob("*.whl"))
    if len(wheels) != 1 or wheels[0].is_symlink():
        raise ValueError("staged release wheel is missing")
    expected = (stage_dir / "sha256.txt").read_text(encoding="ascii").strip()
    if not re.fullmatch(r"[0-9a-f]{64}", expected) or _sha(wheels[0]) != expected:
        raise ValueError("staged release checksum mismatch")
    old_sha = _sha(current) if current.is_file() else None
    pending = current.with_suffix(".part")
    if pending.exists() or pending.is_symlink():
        raise ValueError("update payload stage already exists")
    try:
        shutil.copyfile(wheels[0], pending)
        if _sha(pending) != expected:
            raise ValueError("copied release checksum mismatch")
        _write_marker(marker, {"new_sha256": expected, "old_sha256": old_sha,
                               "attempts": 0, "state": "pending"})
        if current.exists():
            os.replace(current, previous)
        os.replace(pending, current)
    except Exception:
        if previous.exists() and not current.exists():
            os.replace(previous, current)
        marker.unlink(missing_ok=True)
        raise
    finally:
        pending.unlink(missing_ok=True)
    return {"state": "pending", "current_sha256": expected, "previous_sha256": old_sha}


def rollback_update(deployment_dir: Path) -> dict:
    current, previous, marker = _deployment_paths(deployment_dir)
    if not marker.is_file():
        raise ValueError("no pending update")
    state = json.loads(marker.read_text(encoding="utf-8"))
    old_sha = state.get("old_sha256")
    if old_sha is not None:
        if not previous.is_file() or _sha(previous) != old_sha:
            raise ValueError("previous release checksum mismatch")
        os.replace(previous, current)
    else:
        current.unlink(missing_ok=True)
    marker.unlink()
    return {"state": "rolled_back", "current_sha256": old_sha}


def bootstrap_update(deployment_dir: Path) -> dict:
    """Count a startup attempt; roll back a wheel slot after three failures."""
    current, _previous, marker = _deployment_paths(deployment_dir)
    if not marker.is_file():
        return {"state": "idle"}
    state = json.loads(marker.read_text(encoding="utf-8"))
    if (state.get("state") != "pending" or type(state.get("attempts")) is not int
            or not 0 <= state["attempts"] <= 3):
        raise ValueError("update marker is invalid")
    if not current.is_file() or _sha(current) != state.get("new_sha256"):
        return rollback_update(deployment_dir)
    state["attempts"] += 1
    if state["attempts"] >= 3:
        return rollback_update(deployment_dir)
    _write_marker(marker, state)
    return {"state": "pending", "attempts": state["attempts"]}


def confirm_update(deployment_dir: Path) -> dict:
    current, previous, marker = _deployment_paths(deployment_dir)
    if not marker.is_file():
        raise ValueError("no pending update")
    state = json.loads(marker.read_text(encoding="utf-8"))
    if not current.is_file() or _sha(current) != state.get("new_sha256"):
        raise ValueError("active release checksum mismatch")
    if previous.exists() and (state.get("old_sha256") is None
                              or _sha(previous) != state["old_sha256"]):
        raise ValueError("previous release checksum mismatch")
    previous.unlink(missing_ok=True)
    marker.unlink()
    return {"state": "confirmed", "current_sha256": state["new_sha256"]}
