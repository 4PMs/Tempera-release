"""What the Agent's verifier said about each finding of a Run, read from verification-shadow.json.

Rules this module keeps:
- A shadow verdict is advisory. ``counts_as_confirmed`` is always False: a finding becomes confirmed only the
  way the Console already decides it (an assessment a person accepted), never from this file.
- Having evidence is not a verdict. ``evidence_present`` and ``verification_state`` are separate fields, and the
  state comes from the verifier's verdict alone. No verdict, or a verifier error, is ``not_verified``.
- The verdict is passed through as the Agent wrote it; nothing here re-derives or upgrades it.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

FILE = "verification-shadow.json"
MAX_BYTES = 8 * 1024 * 1024
STATES = ("verified", "refuted", "inconclusive")


def _load(root: Path) -> dict[str, Any]:
    path = root / FILE
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_BYTES:
            return {}
        value = json.loads(path.read_bytes())
    except (OSError, ValueError, UnicodeError):
        return {}
    return value if isinstance(value, dict) else {}


def _finding(item: Any) -> dict[str, Any] | None:
    if not isinstance(item, dict):
        return None
    finding = item.get("finding") if isinstance(item.get("finding"), dict) else {}
    verdict = item.get("verdict") if isinstance(item.get("verdict"), dict) else None
    named = verdict.get("verdict") if verdict else None
    refs = [ref for ref in finding.get("evidence_refs") or [] if isinstance(ref, str)]
    return {
        "name": finding.get("name"),
        "severity": finding.get("severity"),
        "endpoint_key": finding.get("endpoint_key"),
        "evidence_refs": refs,
        "evidence_present": bool(refs),
        "legacy_status": item.get("legacy_status"),
        "verdict": verdict,
        "verification_state": named if named in STATES else "not_verified",
        "error": item.get("error") if isinstance(item.get("error"), str) else None,
    }


def read(root: Path) -> dict[str, Any]:
    """The verifier's results for a Run, or an empty view when it recorded none."""
    data = _load(root)
    findings = [row for row in map(_finding, data.get("results") or []) if row is not None]
    return {
        "mode": data.get("mode") if isinstance(data.get("mode"), str) else None,
        "counts_as_confirmed": False,
        "metrics": data.get("metrics") if isinstance(data.get("metrics"), dict) else None,
        "findings": findings,
    }
