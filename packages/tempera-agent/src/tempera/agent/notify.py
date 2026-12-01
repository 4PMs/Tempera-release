"""Local notification preview primitives from ARTEX notify/render.go and mask.go.

Rendering is deliberately separate from delivery. No destination is contacted.
"""
from __future__ import annotations

from pathlib import Path

from tempera.agent.offensive_review import _redact
from tempera.db.tasks import TaskStore
from tempera.evidence.store import EvidenceStore

MASKED_PREFIX = "__masked__"


def masked_value(secret: str) -> str:
    if not isinstance(secret, str):
        raise TypeError("secret must be text")
    return MASKED_PREFIX if len(secret) <= 6 else f"{MASKED_PREFIX}:…{secret[-6:]}"


def truncate_bytes(value: str, limit: int) -> str:
    if limit <= 0 or len(value.encode("utf-8")) <= limit:
        return value
    suffix = "…" if limit >= 3 else ""
    budget = limit - len(suffix.encode("utf-8"))
    result = bytearray()
    for character in value:
        encoded = character.encode("utf-8")
        if len(result) + len(encoded) > budget:
            break
        result.extend(encoded)
    return result.decode("utf-8") + suffix


def one_line(value: str, limit: int) -> str:
    value = " ".join(value.split())
    if limit <= 0 or len(value) <= limit:
        return value
    return value[:limit] if limit <= 1 else value[:limit - 1] + "…"


def preview_finding(run_dir: Path, finding_id: int, *, byte_limit: int = 4096) -> dict:
    if type(finding_id) is not int or finding_id < 1:
        raise ValueError("finding ID must be positive")
    if type(byte_limit) is not int or not 64 <= byte_limit <= 65536:
        raise ValueError("notification byte limit is invalid")
    store = TaskStore(Path(run_dir) / "tasks.sqlite3", readonly=True)
    finding = EvidenceStore(Path(run_dir) / "evidence", store).show_finding(finding_id)
    title = one_line(_redact(finding["name"]), 120)
    summary = one_line(_redact(finding["summary"]), 1200)
    message = truncate_bytes(
        f"[Tempera Finding #{finding_id}] {title}\nSeverity: {finding['severity']}\n"
        f"Status: {finding['status']}\n{summary}", byte_limit)
    return {"finding_id": finding_id, "message": message,
            "evidence_count": len(finding["evidence"]), "delivery": "preview_only"}
