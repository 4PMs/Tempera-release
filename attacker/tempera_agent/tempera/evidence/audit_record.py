"""Common contract and persistence lifecycle for audit records."""
from __future__ import annotations

import json
from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Generic, TypeVar

from tempera.evidence.redaction import redact

AUDIT_SCHEMA_VERSION = 1


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(frozen=True, kw_only=True)
class AuditRecord(ABC):
    """Base contract shared by concrete audit record payloads."""

    record_kind: str
    evidence_envelope: dict[str, Any]
    evidence_event_ids: tuple[str, ...] = ()
    schema_version: int = AUDIT_SCHEMA_VERSION
    run_id: str | None = None
    occurred_at: str = field(default_factory=_utc_now_iso)

    @property
    @abstractmethod
    def record_id(self) -> str:
        """Return the concrete record's stable identifier."""

    def to_dict(self) -> dict[str, Any]:
        """Serialize the concrete dataclass, including subclass fields."""
        return asdict(self)

    @staticmethod
    def common_fields_from_dict(payload: Mapping[str, Any]) -> dict[str, Any]:
        """Read shared metadata, including legacy run IDs stored only in envelopes."""
        evidence_envelope = payload["evidence_envelope"]
        return {
            "record_kind": payload["record_kind"],
            "evidence_envelope": evidence_envelope,
            "evidence_event_ids": tuple(payload.get("evidence_event_ids") or ()),
            "schema_version": payload.get("schema_version", AUDIT_SCHEMA_VERSION),
            "run_id": payload.get("run_id", evidence_envelope.get("run_id")),
            "occurred_at": payload.get("occurred_at") or _utc_now_iso(),
        }

    @classmethod
    @abstractmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> AuditRecord:
        """Reconstruct a concrete record from its persisted safe payload."""


AuditRecordT = TypeVar("AuditRecordT", bound=AuditRecord)


class AuditStore(Generic[AuditRecordT]):
    """Own common append-only ID, redaction, persistence, and listing behavior."""

    def __init__(
        self,
        artifact_dir: str,
        *,
        subdirectory: str,
        record_prefix: str,
        record_type: type[AuditRecordT],
        secret_provider: Callable[[], tuple[str, ...]] | None = None,
        run_id: str | None = None,
    ) -> None:
        self.artifact_dir = Path(artifact_dir) / subdirectory
        self.artifact_dir.mkdir(parents=True, exist_ok=True)
        self.secret_provider = secret_provider or (lambda: ())
        self.run_id = run_id
        self._record_prefix = record_prefix
        self._record_type = record_type
        existing = [
            int(path.stem.rsplit("_", 1)[-1])
            for path in self.artifact_dir.glob(f"{record_prefix}_*.json")
            if path.stem.rsplit("_", 1)[-1].isdigit()
        ]
        self._next_number = max(existing, default=0) + 1
        self._records: list[AuditRecordT] = []

    def _allocate_record_id(self) -> str:
        record_id = f"{self._record_prefix}_{self._next_number:04d}"
        self._next_number += 1
        return record_id

    def _persist(self, record: AuditRecordT) -> AuditRecordT:
        payload = redact(record.to_dict(), known_secrets=self.secret_provider())
        (self.artifact_dir / f"{record.record_id}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        safe_record = self._record_type.from_dict(payload)
        self._records.append(safe_record)
        return safe_record

    def records(self) -> tuple[AuditRecordT, ...]:
        return tuple(self._records)