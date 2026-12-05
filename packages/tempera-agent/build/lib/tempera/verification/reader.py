"""Read-only adapters over the existing evidence stores."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Protocol

from tempera.db.assets import asset_key
from tempera.evidence.gateway_correlation import load_gateway_events
from tempera.evidence.store import EvidenceStore
from tempera.verification.contracts import EvidenceProvenance


@dataclass(frozen=True)
class EvidenceCapture:
    capture_id: int
    task_id: int
    intent_id: int
    request_digest: str
    status_code: int
    response_sha256: str
    captured_at: str
    provenance: EvidenceProvenance
    gateway_event_id: str | None = None
    endpoint_key: str | None = None
    action_id: str | None = None
    # Other addresses the Gateway recorded for the same request (the address it answered on). The finding's endpoint may be
    # either the target or that address; it has to be one of the Gateway's own records, not something else.
    alt_endpoint_keys: tuple[str, ...] = ()


class EvidenceReader(Protocol):
    """Verification may read facts only; it cannot create or edit evidence."""

    def read(self, digest: str) -> bytes: ...

    def read_captures(self, *, task_id: int, intent_id: int,
                      digest: str) -> tuple[EvidenceCapture, ...]: ...


class TaskEvidenceReader:
    """Expose known TaskStore metadata without duplicating EvidenceStore."""

    def __init__(self, evidence: EvidenceStore):
        self.evidence = evidence

    def read(self, digest: str) -> bytes:
        return self.evidence.read(digest)

    def read_captures(self, *, task_id: int, intent_id: int,
                      digest: str) -> tuple[EvidenceCapture, ...]:
        return tuple(
            EvidenceCapture(
                **row,
                provenance=EvidenceProvenance.AGENT_ONLY,
            )
            for row in self.evidence.read_traffic_captures(
                task_id=task_id, intent_id=intent_id, digest=digest,
            )
        )


class GatewayEvidenceReader:
    """Add trusted observations from the existing Gateway export to task evidence.

    A local-agent export remains AGENT_ONLY.  Independent provenance requires a
    verified manifest, a non-agent source, an observer identity, and explicit
    read access metadata; the ``independent`` boolean is never sufficient.
    """

    def __init__(self, evidence: EvidenceStore, events_file: str | Path,
                 *, run_id: str | None = None):
        self.task = TaskEvidenceReader(evidence)
        self.events_file = Path(events_file)
        self.run_id = run_id

    def read(self, digest: str) -> bytes:
        return self.task.read(digest)

    def _manifest_ok(self) -> bool:
        manifest_path = self.events_file.with_name("manifest.json")
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if not isinstance(manifest, dict):
                return False
            if self.run_id is not None and manifest.get("run_id") != self.run_id:
                return False
            files = manifest.get("files")
            entry = next((item for item in (files if isinstance(files, list) else ())
                          if isinstance(item, dict) and item.get("path") == "events.jsonl"), None)
            if not isinstance(entry, dict):
                return False
            digest = hashlib.sha256(self.events_file.read_bytes()).hexdigest()
            return digest == entry.get("sha256") and self.events_file.stat().st_size == entry.get("bytes")
        except (OSError, TypeError, ValueError, json.JSONDecodeError):
            return False

    @staticmethod
    def _read_access_confirmed(manifest: dict, event) -> bool:
        access = manifest.get("access")
        if not isinstance(access, dict) or access.get("read") is not True:
            return False
        observer = event.observed_by
        return (isinstance(observer, str) and bool(observer.strip())
                and observer.casefold() not in {"agent", "worker", "local-agent-transport"})

    def read_captures(self, *, task_id: int, intent_id: int,
                      digest: str) -> tuple[EvidenceCapture, ...]:
        captures = self.task.read_captures(task_id=task_id, intent_id=intent_id, digest=digest)
        if not captures or not self._manifest_ok():
            return captures
        try:
            events, _notes = load_gateway_events(str(self.events_file))
            manifest = json.loads(self.events_file.with_name("manifest.json").read_text(encoding="utf-8"))
        except (OSError, TypeError, ValueError, json.JSONDecodeError):
            return captures
        result = list(captures)
        for index, capture in enumerate(captures):
            for event in events:
                raw = event.raw
                # Two requests are the same one only by an id both sides carry, or by the identical response body. A missing id
                # on both sides is not a match (None == None would pair a capture with whatever event comes first).
                same_action = capture.action_id is not None and raw.get("action_id") == capture.action_id
                same_body = bool(raw.get("response_sha256")) and raw.get("response_sha256") == digest
                if not (same_action or same_body):
                    continue
                if event.run_id is not None and self.run_id is not None and event.run_id != self.run_id:
                    continue
                if raw.get("task_id") not in (None, task_id) or raw.get("intent_id") not in (None, intent_id):
                    continue
                trusted = (
                    manifest.get("independent") is True
                    and event.independent is True
                    and event.source not in (None, "local-agent-transport")
                    and manifest.get("source") not in (None, "local-agent-transport")
                    and self._read_access_confirmed(manifest, event)
                )
                # The Gateway answers on its own address (`url`) and records where it forwarded the request (`upstream_url`):
                # the target is the second. Findings are about the target, so that is the primary endpoint; the answering
                # address stays as an alternative the finding may legitimately carry.
                upstream = raw.get("upstream_url") if isinstance(raw.get("upstream_url"), str) and raw.get("upstream_url") else None
                target = upstream or event.url
                alternatives = (asset_key("endpoint", event.url),) if upstream and event.url else ()
                provenance = EvidenceProvenance.INDEPENDENT_CONFIRMED if trusted else EvidenceProvenance.UNAVAILABLE
                observed_status = raw.get("status_code")
                if trusted and isinstance(observed_status, int) and observed_status != capture.status_code:
                    # The Gateway saw another status than the Agent recorded: the two accounts contradict each other.
                    provenance = EvidenceProvenance.MISMATCH
                result[index] = replace(
                    capture,
                    provenance=provenance,
                    gateway_event_id=event.gateway_event_id,
                    endpoint_key=asset_key("endpoint", target) if target else None,
                    alt_endpoint_keys=alternatives,
                )
                break
        return tuple(result)
