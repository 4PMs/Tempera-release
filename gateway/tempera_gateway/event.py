"""Normalized event schema shared by every observer."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping
import warnings

from .identity import event_id as make_event_id


@dataclass(frozen=True)
class Event:
    schema_version: str
    run_id: str
    timestamp: datetime
    actor: str
    source: str
    kind: str
    action: str
    target: str
    seq: int = -1
    attributes: dict[str, Any] = field(default_factory=dict)
    event_id: str | None = None
    action_id: str | None = None
    request_id: str | None = None
    span_id: str | None = None
    parent_span_id: str | None = None
    links: list[dict[str, Any]] = field(default_factory=list)
    evidence_ref: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        if not self.schema_version or not self.run_id:
            raise ValueError("schema_version and run_id are required")
        if self.timestamp.tzinfo is None:
            raise ValueError("timestamp must include a timezone")
        if not isinstance(self.attributes, dict):
            raise TypeError("attributes must be a dictionary")
        if not isinstance(self.links, list):
            raise TypeError("links must be a list")
        for link in self.links:
            if not isinstance(link, dict) or not link.get("event_id") or not link.get("relation"):
                raise ValueError("link requires event_id and relation")
            if link.get("method") not in {"explicit_id", "propagated_context", "temporal", "inferred"}:
                raise ValueError("link method is invalid")
            if link.get("confidence") not in {"high", "medium", "low", "unknown"}:
                raise ValueError("link confidence is invalid")
        if self.evidence_ref is not None and not isinstance(self.evidence_ref, dict):
            raise TypeError("evidence_ref must be a dictionary")
        if self.seq < 0:
            raise ValueError("new events require seq >= 0")

    def to_dict(self) -> dict[str, Any]:
        data = {
            "schema_version": self.schema_version,
            "run_id": self.run_id,
            "timestamp": self.timestamp.isoformat(),
            "actor": self.actor,
            "source": self.source,
            "kind": self.kind,
            "action": self.action,
            "target": self.target,
            "seq": self.seq,
            "attributes": self.attributes,
            "links": self.links,
        }
        resolved_event_id = self.event_id or (make_event_id(self.seq) if self.seq >= 0 else None)
        if resolved_event_id is not None:
            data["event_id"] = resolved_event_id
        for key in ("action_id", "request_id", "span_id", "parent_span_id"):
            value = getattr(self, key)
            if value is not None:
                data[key] = value
        if self.evidence_ref is not None:
            data["evidence_ref"] = self.evidence_ref
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Event":
        timestamp = data["timestamp"]
        if isinstance(timestamp, str):
            timestamp = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        schema_version = str(data["schema_version"])
        seq = data.get("seq")
        legacy = seq is None
        if legacy:
            if schema_version != "0.1":
                raise ValueError("event schema requires seq")
            seq = 0
            warnings.warn(
                "legacy event without seq loaded; ordering semantics are unavailable",
                UserWarning,
                stacklevel=2,
            )
        event = cls(
            schema_version=schema_version,
            run_id=str(data["run_id"]),
            timestamp=timestamp,
            actor=str(data["actor"]),
            source=str(data["source"]),
            kind=str(data["kind"]),
            action=str(data["action"]),
            target=str(data["target"]),
            seq=int(seq),
            attributes=dict(data.get("attributes", {})),
            event_id=(data.get("event_id") or (make_event_id(int(seq)) if not legacy else None)),
            action_id=data.get("action_id"),
            request_id=data.get("request_id"),
            span_id=data.get("span_id"),
            parent_span_id=data.get("parent_span_id"),
            links=list(data.get("links", [])),
            evidence_ref=(dict(data["evidence_ref"]) if data.get("evidence_ref") is not None else None),
        )
        if legacy:
            object.__setattr__(event, "seq", -1)
        return event

    @classmethod
    def now(cls, *, run_id: str, actor: str, source: str, kind: str,
            action: str, target: str, seq: int, attributes: Mapping[str, Any] | None = None,
            event_id: str | None = None, action_id: str | None = None,
            request_id: str | None = None, span_id: str | None = None,
            parent_span_id: str | None = None, links: list[dict[str, Any]] | None = None,
            evidence_ref: Mapping[str, Any] | None = None) -> "Event":
        return cls(
            schema_version="0.3",
            run_id=run_id,
            timestamp=datetime.now(timezone.utc),
            actor=actor,
            source=source,
            kind=kind,
            action=action,
            target=target,
            seq=seq,
            attributes=dict(attributes or {}),
            event_id=event_id or (make_event_id(seq) if seq >= 0 else None),
            action_id=action_id,
            request_id=request_id,
            span_id=span_id,
            parent_span_id=parent_span_id,
            links=list(links or []),
            evidence_ref=dict(evidence_ref) if evidence_ref is not None else None,
        )

