"""Bundled ARTEX skill discovery without executing skill instructions."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

import yaml

_BUNDLED = Path(__file__).resolve().parents[1] / "skills"


def _name(value: str) -> bool:
    return bool(re.fullmatch(r"[a-z\u0080-\uffff][a-z0-9\u0080-\uffff]*(?:-[a-z0-9\u0080-\uffff]+)*", value)
                and len(value) <= 64)


def _metadata(body: str) -> dict:
    if not body.startswith("---\n"):
        return {}
    end = body.find("\n---\n", 4)
    if end < 0:
        return {}
    parsed = yaml.safe_load(body[4:end])
    return parsed if isinstance(parsed, dict) else {}


def list_skills(root: Path = _BUNDLED) -> list[dict]:
    root = Path(root).resolve()
    output = []
    if not root.is_dir():
        return output
    for directory in sorted(root.iterdir()):
        if not directory.is_dir() or directory.is_symlink() or not _name(directory.name):
            continue
        path = directory / "SKILL.md"
        if not path.is_file() or path.is_symlink() or path.stat().st_size > 128 * 1024:
            continue
        raw = path.read_bytes()
        body = raw.decode("utf-8", errors="strict")
        metadata = _metadata(body)
        output.append({"name": directory.name,
                       "description": str(metadata.get("description", ""))[:1000],
                       "sha256": hashlib.sha256(raw).hexdigest(),
                       "has_frontmatter": bool(metadata)})
    return output


def read_skill(name: str, root: Path = _BUNDLED) -> dict:
    if not isinstance(name, str) or not _name(name):
        raise ValueError("invalid skill name")
    root = Path(root).resolve()
    path = root / name / "SKILL.md"
    if path.parent.is_symlink() or path.is_symlink() or not path.is_file():
        raise ValueError("skill not found")
    raw = path.read_bytes()
    if len(raw) > 128 * 1024:
        raise ValueError("skill exceeds size limit")
    return {"name": name, "content": raw.decode("utf-8", errors="strict"),
            "sha256": hashlib.sha256(raw).hexdigest()}
