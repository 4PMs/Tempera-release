"""Seal local Agent transport observations as a Run-scoped Gateway export."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

import httpx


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


def existing_independent_gateway_evidence(root: Path, run_id: str) -> dict[str, Any] | None:
    """Use a Gateway-owned export already sealed for this exact mobile Run.

    Mobile Safe Proof is collected as a separately approved operation.  A
    local transport export must never overwrite that independently sealed
    result when the Run is finalized.
    """
    export = root / "gateway-export"
    try:
        manifest = json.loads((export / "manifest.json").read_text(encoding="utf-8"))
        events = [
            json.loads(line)
            for line in (export / "events.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
    except (OSError, ValueError):
        return None
    if not isinstance(manifest, dict) or manifest.get("run_id") != run_id or manifest.get("independent") is not True:
        return None
    return {
        "run_id": run_id,
        "status": "finalized",
        "source": "gateway",
        "independent": True,
        "manifest": manifest,
        "events": events,
    }


class GatewayControllerClient:
    """Small client for the Docker-local Gateway Controller control plane."""

    def __init__(self, base_url: str, evidence_root: Path, *, timeout: float = 20.0):
        self.base_url = base_url.rstrip("/")
        self.evidence_root = Path(evidence_root)
        self.client = httpx.Client(timeout=timeout)

    @classmethod
    def from_environment(cls) -> "GatewayControllerClient | None":
        base_url = os.getenv("TEMPERA_GATEWAY_CONTROLLER_URL", "").strip()
        if not base_url:
            return None
        return cls(base_url, Path(os.getenv("TEMPERA_GATEWAY_EVIDENCE_ROOT", "/gateway-evidence")))

    def close(self) -> None:
        self.client.close()

    def start(self, run_id: str, upstream: str, *, max_requests_per_second: float | None = None,
              auth_profile: str | None = None, allowed_origins: list[str] | None = None,
              session_cookies: bool = False) -> dict[str, Any]:
        payload: dict[str, Any] = {"run_id": run_id, "upstream": upstream}
        if max_requests_per_second:
            payload["max_requests_per_second"] = max_requests_per_second
        if auth_profile:
            payload["auth_profile"] = auth_profile
        if allowed_origins:
            payload["allowed_origins"] = allowed_origins
        if session_cookies:
            payload["session_cookies"] = True
        response = self.client.post(f"{self.base_url}/api/observer/sessions", json=payload)
        if response.status_code == 409:
            # A completed Run keeps its controller row, but a continuation needs
            # a fresh token pair for the same run id.
            deleted = self.client.delete(f"{self.base_url}/api/observer/sessions/{run_id}")
            deleted.raise_for_status()
            response = self.client.post(f"{self.base_url}/api/observer/sessions", json=payload)
        response.raise_for_status()
        value = response.json()
        if not isinstance(value, dict) or not value.get("gateway_url") or not value.get("gateway_control_token"):
            raise RuntimeError("Gateway Controller returned an incomplete observer session")
        return value

    def finalize(self, run_id: str) -> dict[str, Any]:
        response = self.client.post(f"{self.base_url}/api/observer/sessions/{run_id}/finalize")
        response.raise_for_status()
        value = response.json()
        return value if isinstance(value, dict) else {}

    def seal_into(self, run_id: str, destination: Path) -> dict[str, Any]:
        """Seal the read-only Controller evidence into the Console Run archive."""
        from tempera_gateway.seal import seal_export

        source = self.evidence_root / run_id
        if not source.is_dir():
            raise RuntimeError("Gateway evidence directory is unavailable")
        return seal_export(source, destination)


def independent_gateway_evidence(root: Path, run_id: str, client: GatewayControllerClient | None,
                                 actions: list[dict[str, Any]]) -> dict[str, Any]:
    if client is None:
        return seal_gateway_export(root, run_id, actions)
    destination = root / "gateway-export"
    try:
        client.finalize(run_id)
        manifest = client.seal_into(run_id, destination)
        events_path = destination / "events.jsonl"
        events = [json.loads(line) for line in events_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        return {"run_id": run_id, "status": "finalized", "source": "gateway",
                "independent": True, "manifest": manifest, "events": events}
    except Exception as exc:
        # Never downgrade a failed independent capture to local-agent evidence.
        return {"run_id": run_id, "status": "failed", "source": "gateway-controller",
                "independent": False, "manifest": {}, "events": [],
                "error": str(exc)[:300]}
