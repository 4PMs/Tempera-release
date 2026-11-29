"""Validated, immutable view of a pinned v1 VM inventory (never target scope)."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime

from tempera.evidence.envelope import EvidenceRef
from tempera.state.operation import (
    VM_MEMBER_KINDS,
    _asset,
    _fields,
    _inventory,
    _items,
    _vm_id,
)

_TIME = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?"
    r"(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)


@dataclass(frozen=True, slots=True)
class SourceRecord:
    ref: EvidenceRef
    source_id: str
    source_record_id: str
    observed_at: str | None

    def to_dict(self):
        return {
            "ref": self.ref.to_dict(),
            "source_id": self.source_id,
            "source_record_id": self.source_record_id,
            "observed_at": self.observed_at,
        }


def _source(row, task_id, snapshot_source, vm, member):
    _fields(row, {"source_id", "source_record_id", "ref", "original", "observed_at"})
    source, record = _vm_id(row["source_id"]), _vm_id(row["source_record_id"])
    if source != snapshot_source:
        raise ValueError("observation from a different VM snapshot")
    when = row["observed_at"]
    if when is not None and (
        not isinstance(when, str)
        or not _TIME.fullmatch(when)
        or datetime.fromisoformat(when).tzinfo is None
    ):
        raise ValueError("invalid VM observation time")
    if row["original"] != {
        "record_id": record,
        "vm_id": vm.identifier,
        **member._asdict(),
        "observed_at": when,
    }:
        raise ValueError("inconsistent VM observation original")
    identity = json.dumps([task_id, source, record], separators=(",", ":")).encode(
        "ascii"
    )
    ref = EvidenceRef(
        "tempera_recon", "vm_observation", hashlib.sha256(identity).hexdigest()
    )
    if ref.to_dict() != row["ref"]:
        raise ValueError("invalid VM observation reference")
    return SourceRecord(ref, source, record, when)


@dataclass(frozen=True, slots=True)
class VMRelationship:
    kind: str
    identifier: str
    observations: tuple[SourceRecord, ...]

    def to_dict(self):
        return {
            "kind": self.kind,
            "identifier": self.identifier,
            "source_refs": [s.ref.to_dict() for s in self.observations],
        }


@dataclass(frozen=True, slots=True)
class VMReview:
    vm_id: str
    report_ref: EvidenceRef
    snapshot_source_id: str
    relationships: tuple[VMRelationship, ...]
    complete_kinds: tuple[str, ...]

    @classmethod
    def from_verified(cls, payload, ref):
        task_id = _vm_id(payload["task_id"])
        snapshot = payload["snapshot"]
        _fields(snapshot, {"task_id", "source_id"})
        source_id = _vm_id(snapshot["source_id"])
        if snapshot["task_id"] != task_id:
            raise ValueError("inconsistent VM snapshot task")
        vm, assets = _inventory(payload)
        if (
            vm.kind != "vm"
            or payload["initial_target"].get("original") != vm.identifier
        ):
            raise ValueError("inconsistent original VM seed")
        complete = (
            _items(payload, "complete_kinds") if "complete_kinds" in payload else []
        )
        if any(k not in VM_MEMBER_KINDS for k in complete) or len(set(complete)) != len(
            complete
        ):
            raise ValueError("invalid complete VM categories")

        seen_members, seen_refs = set(), set()
        relationships = []
        for rel in _items(payload, "confirmed_relationships"):
            _fields(rel, {"kind", "vm", "member", "observations"})
            member = _asset(rel["member"])
            if (
                rel["kind"] != "vm_contains"
                or _asset(rel["vm"]) != vm
                or member not in assets
                or member.kind not in VM_MEMBER_KINDS
                or member in seen_members
            ):
                raise ValueError("invalid VM relationship")
            seen_members.add(member)
            rows = tuple(
                _source(row, task_id, source_id, vm, member)
                for row in _items(rel, "observations")
            )
            for row in rows:
                if row.ref in seen_refs:
                    raise ValueError("duplicate VM observation")
                seen_refs.add(row.ref)
            relationships.append(VMRelationship(*member, rows))
        return cls(vm.identifier, ref, source_id, tuple(relationships), tuple(complete))

    @property
    def sources(self):
        return tuple(s for r in self.relationships for s in r.observations)

    def to_dict(self):
        confirmed = [r for r in self.relationships if r.observations]
        covered = {r.kind for r in confirmed}
        return {
            "vm_id": self.vm_id,
            "report_ref": self.report_ref.to_dict(),
            "relationships": [r.to_dict() for r in confirmed],
            "unconfirmed": [
                k
                for k in VM_MEMBER_KINDS
                if k not in covered and k not in self.complete_kinds
            ],
            "complete_kinds": list(self.complete_kinds),
        }
