"""Seal local Agent transport observations as a Run-scoped Gateway export."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def seal_gateway_export(root: Path, run_id: str, actions: list[dict[str, Any]]) -> dict[str, Any]:
    """Persist one immutable, run-scoped observation file for local execution.

    This is transport evidence from the local Agent, not an independent MITM capture.
    """
    events = []
    for index, action in enumerate(actions):
        if not isinstance(action, dict):
            continue
        raw = action.get("action") if isinstance(action.get("action"), dict) else action
        url = raw.get("url") or raw.get("target") or raw.get("path")
        if not url:
            continue
        status = raw.get("status_code") or raw.get("status")
        if not isinstance(status, int):
            try:
                status = int(status)
            except (TypeError, ValueError):
                status = None
        action_id = str(action.get("action_id") or raw.get("action_id") or f"local-action-{index + 1}")
        events.append({
            "event_id": f"gateway-{index + 1}",
            "request_id": f"gateway-request-{index + 1}",
            "run_id": run_id,
            "action_id": action_id,
            "timestamp": action.get("timestamp"),
            "method": str(raw.get("method") or "GET").upper(),
            "url": str(url),
            "status_code": status,
            "observation_status": "target_received" if status is not None else "unknown",
            "source": "local-agent-transport",
            "independent": False,
            "correlation_method": "local_agent_transport",
        })

    export = root / "gateway-export"
    export.mkdir(parents=True, exist_ok=True)
    events_path = export / "events.jsonl"
    events_path.write_text("".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in events), encoding="utf-8")
    files = [{"path": "events.jsonl", "sha256": _sha(events_path), "bytes": events_path.stat().st_size}]
    canonical = json.dumps(files, sort_keys=True, separators=(",", ":")).encode()
    manifest = {
        "algorithm": "sha256",
        "run_id": run_id,
        "source": "local-agent-transport",
        "independent": False,
        "files": files,
        "file_count": len(files),
        "sha256": hashlib.sha256(canonical).hexdigest(),
    }
    (export / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    return {"run_id": run_id, "status": "finalized", "source": "local-agent-transport", "independent": False, "manifest": manifest, "events": events}
