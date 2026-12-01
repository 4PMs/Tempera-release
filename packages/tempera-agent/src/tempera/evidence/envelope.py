"""Common identification envelope for persisted Tempera evidence records.

The envelope standardizes correlation metadata without merging the separate planner,
action-audit, and wire/effect stores. Existing top-level fields remain available for
backward compatibility.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from typing import Any, ClassVar

# Keep the runtime writers on their original wire format.
EVIDENCE_ENVELOPE_VERSION = 1
CROSS_PACKAGE_ENVELOPE_VERSION = 2


def _identifier(value: Any, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")


@dataclass(frozen=True)
class EvidenceRef:
    package: str
    record_kind: str
    record_id: str
    run_id: str | None = None
    source_ref: str | None = None
    observation_id: str | None = None

    def __post_init__(self) -> None:
        for name in ("package", "record_kind", "record_id"):
            _identifier(getattr(self, name), name)
        for name in ("run_id", "source_ref", "observation_id"):
            if getattr(self, name) is not None:
                _identifier(getattr(self, name), name)

    def to_dict(self) -> dict[str, str]:
        return {k: v for k, v in asdict(self).items() if v is not None}

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> EvidenceRef:
        if not isinstance(raw, Mapping):
            raise ValueError("reference must be a mapping")  # noqa: TRY004 - persisted schema error
        try:
            return cls(**raw)
        except TypeError as exc:
            raise ValueError("invalid typed reference fields") from exc


@dataclass(frozen=True)
class EvidenceEnvelope:
    references: ClassVar[tuple[EvidenceRef, ...]] = ()
    version: int
    record_id: str
    record_kind: str
    run_id: str | None
    action_id: str | None
    action_digest: str | None
    domain: str | None

    @property
    def citation(self) -> EvidenceRef:
        return EvidenceRef("tempera", self.record_kind, self.record_id, self.run_id)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, kw_only=True)
class CrossPackageEnvelope(EvidenceEnvelope):
    producer_package: str
    source_ref: str | None = None
    observation_id: str | None = None
    version: int = CROSS_PACKAGE_ENVELOPE_VERSION
    run_id: str | None = None
    action_id: str | None = None
    action_digest: str | None = None
    domain: str | None = None
    references: tuple[EvidenceRef, ...] = ()

    def __post_init__(self) -> None:
        if (
            type(self.version) is not int
            or self.version != CROSS_PACKAGE_ENVELOPE_VERSION
        ):
            raise ValueError("invalid cross-package envelope version")
        for name in ("producer_package", "record_kind", "record_id"):
            _identifier(getattr(self, name), name)
        for name in (
            "run_id",
            "action_id",
            "action_digest",
            "domain",
            "source_ref",
            "observation_id",
        ):
            if getattr(self, name) is not None:
                _identifier(getattr(self, name), name)
        if not isinstance(self.references, tuple) or not all(
            isinstance(ref, EvidenceRef) for ref in self.references
        ):
            raise ValueError("references must be a tuple of typed references")

    @property
    def citation(self) -> EvidenceRef:
        return EvidenceRef(
            self.producer_package,
            self.record_kind,
            self.record_id,
            self.run_id,
            self.source_ref,
            self.observation_id,
        )

    def to_dict(self) -> dict[str, Any]:
        result = {
            k: v for k, v in asdict(self).items() if v is not None and k != "references"
        }
        if self.references:
            result["references"] = [ref.to_dict() for ref in self.references]
        return result

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> CrossPackageEnvelope:
        if "version" not in raw:
            raise ValueError("missing cross-package envelope version")
        fields = dict(raw)
        refs = fields.pop("references", [])
        if not isinstance(refs, list):
            raise ValueError("references must be an array")  # noqa: TRY004 - persisted schema error
        try:
            return cls(
                **fields, references=tuple(EvidenceRef.from_dict(ref) for ref in refs)
            )
        except TypeError as exc:
            raise ValueError("invalid cross-package envelope fields") from exc


def domain_for_action_type(action_type: str | None) -> str | None:
    if action_type is None:
        return None
    if action_type == "http_request":
        return "http"
    if action_type == "shell_command":
        return "shell"
    if action_type == "browser_action":
        return "browser"
    return action_type


def action_payload_digest(action: Any) -> str:
    """Hash the typed payload without re-validating an already-attempted action."""
    encoded = json.dumps(
        action.payload.to_dict(),
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def build_evidence_envelope(
    *,
    record_id: str,
    record_kind: str,
    run_id: str | None,
    action_id: str | None,
    action_digest: str | None,
    domain: str | None,
) -> EvidenceEnvelope:
    envelope = EvidenceEnvelope(
        version=EVIDENCE_ENVELOPE_VERSION,
        record_id=record_id,
        record_kind=record_kind,
        run_id=run_id,
        action_id=action_id,
        action_digest=action_digest,
        domain=domain,
    )
    _validate_envelope(envelope)
    return envelope


def read_evidence_envelope(record: Mapping[str, Any]) -> EvidenceEnvelope:
    if "evidence_envelope" in record:
        raw_envelope = record["evidence_envelope"]
        if not isinstance(raw_envelope, Mapping):
            raise ValueError("evidence_envelope must be a mapping")
        if raw_envelope.get("version") == CROSS_PACKAGE_ENVELOPE_VERSION:
            return CrossPackageEnvelope.from_dict(raw_envelope)
        required = {
            "version",
            "record_id",
            "record_kind",
            "run_id",
            "action_id",
            "action_digest",
            "domain",
        }
        if not required.issubset(raw_envelope):
            raise ValueError("evidence_envelope fields are incomplete")
        envelope = EvidenceEnvelope(
            version=raw_envelope["version"],
            record_id=raw_envelope["record_id"],
            record_kind=raw_envelope["record_kind"],
            run_id=raw_envelope["run_id"],
            action_id=raw_envelope["action_id"],
            action_digest=raw_envelope["action_digest"],
            domain=raw_envelope["domain"],
        )
        _validate_envelope(envelope)
        if envelope.version != EVIDENCE_ENVELOPE_VERSION:
            raise ValueError(
                f"unsupported evidence envelope version: {envelope.version!r}"
            )
        return envelope

    record_id = (
        record.get("event_id") or record.get("audit_id") or record.get("turn_id")
    )
    record_kind = record.get("record_kind")
    if not isinstance(record_id, str) or not record_id:
        raise ValueError("legacy evidence record_id is missing")
    if not isinstance(record_kind, str) or not record_kind:
        raise ValueError("legacy evidence record_kind is missing")
    action_id = record.get("action_id", record.get("proposed_action_id"))
    action_digest = record.get("action_digest", record.get("proposed_action_digest"))
    domain = record.get("domain")
    if domain is None:
        action_type = record.get("action_type")
        if action_type is None and isinstance(record.get("proposed_action"), Mapping):
            action_type = record["proposed_action"].get("action_type")
        domain = domain_for_action_type(action_type)
    envelope = EvidenceEnvelope(
        version=0,
        record_id=record_id,
        record_kind=record_kind,
        run_id=record.get("run_id"),
        action_id=action_id,
        action_digest=action_digest,
        domain=domain,
    )
    _validate_envelope(envelope, allow_legacy=True)
    return envelope


def validate_envelope_consistency(
    record: Mapping[str, Any],
    *,
    expected_run_id: str | None = None,
) -> EvidenceEnvelope:
    envelope = read_evidence_envelope(record)
    if isinstance(envelope, CrossPackageEnvelope):
        raise ValueError("cross-package evidence is not a runtime accounting record")  # noqa: TRY004 - persisted schema error
    if envelope.version == 0:
        return envelope

    top_level_id = (
        record.get("event_id") or record.get("audit_id") or record.get("turn_id")
    )
    comparisons = {
        "record_id": (envelope.record_id, top_level_id),
        "record_kind": (envelope.record_kind, record.get("record_kind")),
        "action_id": (
            envelope.action_id,
            record.get("action_id", record.get("proposed_action_id")),
        ),
        "action_digest": (
            envelope.action_digest,
            record.get("action_digest", record.get("proposed_action_digest")),
        ),
        "domain": (envelope.domain, record.get("domain", envelope.domain)),
    }
    for field_name, (envelope_value, top_level_value) in comparisons.items():
        if envelope_value != top_level_value:
            raise ValueError(f"evidence envelope {field_name} mismatch")
    if expected_run_id is not None and envelope.run_id != expected_run_id:
        raise ValueError("evidence envelope run_id mismatch")
    return envelope


def _validate_envelope(
    envelope: EvidenceEnvelope,
    *,
    allow_legacy: bool = False,
) -> None:
    if isinstance(envelope.version, bool) or not isinstance(envelope.version, int):
        raise ValueError(  # noqa: TRY004 - persisted schema errors use ValueError.
            "evidence envelope version must be an integer"
        )
    if not allow_legacy and envelope.version != EVIDENCE_ENVELOPE_VERSION:
        raise ValueError("invalid evidence envelope version")
    if not isinstance(envelope.record_id, str) or not envelope.record_id:
        raise ValueError("evidence envelope record_id is required")
    if not isinstance(envelope.record_kind, str) or not envelope.record_kind:
        raise ValueError("evidence envelope record_kind is required")
    for field_name in ("run_id", "action_id", "action_digest", "domain"):
        value = getattr(envelope, field_name)
        if value is not None and (not isinstance(value, str) or not value):
            raise ValueError(
                f"evidence envelope {field_name} must be a non-empty string or None"
            )
