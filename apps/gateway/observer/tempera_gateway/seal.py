"""Seal a finished observer session into a run-scoped, hash-checked export.

The Gateway observes traffic on its own and writes native evidence (``events.jsonl``, ``status.json``). Whoever reads that
evidence later (the Agent's verifier, the Console) needs to know it is the whole record of one run, unchanged, from an observer
that is not the Agent. This module writes that statement: a flattened ``events.jsonl`` and a ``manifest.json`` with the run id,
the observer, ``independent: true`` and the SHA-256 and size of the events file.

Rules:
- Only a session that stopped cleanly (``status.json`` state ``stopped`` with a matching event count) is sealed, unless the caller
  names the exception, which is then written into the manifest (``session_state``).
- Request headers are never copied: they can carry credentials, and the correlation needs only the action id.
- The export never overwrites an existing one, and the source evidence is never modified.
- The Agent has no part in this: nothing here reads Agent files.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

OBSERVER = "tempera-gateway"
EXPORT_SCHEMA = "tempera.gateway-export.v1"


class SealError(ValueError):
    pass


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _client_url(attributes: dict[str, Any]) -> str | None:
    """The URL the client addressed, rebuilt from the Gateway's own record of the request (scheme, Host, path, query)."""
    headers = attributes.get("headers") if isinstance(attributes.get("headers"), dict) else {}
    host = headers.get("host") or attributes.get("host")
    path = attributes.get("path")
    if not isinstance(host, str) or not host or not isinstance(path, str):
        return None
    query = attributes.get("query") if isinstance(attributes.get("query"), dict) else {}
    suffix = ("?" + urlencode(query, doseq=True)) if query else ""
    return f"{attributes.get('scheme') or 'http'}://{host}{path}{suffix}"


def _flatten(event: dict[str, Any]) -> dict[str, Any]:
    attributes = event.get("attributes") if isinstance(event.get("attributes"), dict) else {}
    if event.get("kind") == "mobile_safe_proof":
        # Preserve only the Gateway-owned, non-sensitive Safe Proof contract.
        # Target process output, app data, and the transient proof value never
        # enter a sealed export.
        allowed = (
            "candidate_id", "package_name", "apk_sha256", "observation",
            "safe_proof_approved", "proof_method_id", "proof_sha256",
        )
        return {
            "run_id": event.get("run_id"),
            "kind": "mobile_safe_proof",
            "source": "gateway",
            "independent": True,
            "observed_by": OBSERVER,
            "attributes": {key: attributes.get(key) for key in allowed},
        }
    identity = attributes.get("policy_identity") if isinstance(attributes.get("policy_identity"), dict) else {}
    action_id = attributes.get("action_id") or identity.get("action_id")
    return {
        "gateway_event_id": attributes.get("event_id") or f"event-{int(event.get('seq', 0)) + 1:06d}",
        "request_id": attributes.get("request_id"),
        "run_id": event.get("run_id"),
        "seq": event.get("seq"),
        "timestamp": event.get("timestamp"),
        "source": "gateway",
        "independent": True,
        "observed_by": OBSERVER,
        "action_id": action_id,
        "correlation_method": "x-tempera-action-id" if action_id else None,
        # Preserve the Gateway's own communication classification.  A 5xx generated
        # by the Gateway is not a target observation and must not be flattened to
        # ``observed`` merely because an HTTP status exists.
        "observation_status": attributes.get("observation_status"),
        "response_source": attributes.get("response_source"),
        "communication_status": attributes.get("communication_status"),
        "method": attributes.get("method"),
        "url": _client_url(attributes),
        "upstream_url": event.get("target"),
        "status_code": attributes.get("status"),
        "response_size": attributes.get("response_size"),
        "response_content_type": attributes.get("response_content_type"),
    }


def seal_export(evidence_run_dir: Path, out_dir: Path, *, allow_open_session: bool = False) -> dict[str, Any]:
    """Write ``out_dir/events.jsonl`` and ``out_dir/manifest.json`` for one observer session; return the manifest."""
    evidence_run_dir, out_dir = Path(evidence_run_dir), Path(out_dir)
    events_path, status_path = evidence_run_dir / "events.jsonl", evidence_run_dir / "status.json"
    if out_dir.exists():
        raise SealError("an export already exists there; it is never overwritten")
    try:
        raw = events_path.read_bytes()
        status = json.loads(status_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SealError("the observer session has no readable events.jsonl and status.json") from exc
    if not isinstance(status, dict):
        raise SealError("status.json is not an object")
    native = []
    for number, line in enumerate(raw.decode("utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except ValueError as exc:
            raise SealError(f"events.jsonl line {number} is not JSON") from exc
        if not isinstance(item, dict):
            raise SealError(f"events.jsonl line {number} is not an object")
        native.append(item)

    run_id = status.get("run_id")
    if not isinstance(run_id, str) or not run_id:
        raise SealError("status.json has no run_id")
    if any(item.get("run_id") != run_id for item in native):
        raise SealError("events belong to more than one run")
    state = status.get("state")
    if state != "stopped" or status.get("event_count") != len(native):
        if not allow_open_session:
            raise SealError("the session did not stop cleanly with a matching event count; refusing to seal")

    exported = [_flatten(item) for item in sorted(native, key=lambda item: int(item.get("seq", 0)))]
    body = "".join(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n" for item in exported).encode("utf-8")
    manifest = {
        "schema": EXPORT_SCHEMA,
        "run_id": run_id,
        "source": "gateway",
        "observer": OBSERVER,
        "independent": True,
        # The observer sits on the request path (reverse proxy), so it read every request and response it forwarded.
        "access": {"read": True},
        "sealed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "session_state": state,
        "event_count": len(exported),
        "source_events_sha256": _sha256(raw),
        "files": [{"path": "events.jsonl", "sha256": _sha256(body), "bytes": len(body)}],
    }
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".seal-", dir=out_dir.parent))
    try:
        (staging / "events.jsonl").write_bytes(body)
        (staging / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                                               encoding="utf-8")
        os.replace(staging, out_dir)
    finally:
        if staging.exists():
            for leftover in staging.iterdir():
                leftover.unlink()
            staging.rmdir()
    return manifest
