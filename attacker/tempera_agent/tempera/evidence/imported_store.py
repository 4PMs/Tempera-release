"""Append-only local store for approved imported artifacts (not execution events)."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections.abc import Iterable
from contextlib import closing, nullcontext
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

from tempera.evidence.envelope import CrossPackageEnvelope, EvidenceRef


class EvidenceCollision(ValueError):
    """A stable citation was submitted with different evidence or provenance."""


@dataclass(frozen=True)
class ImportedArtifact:
    envelope: CrossPackageEnvelope
    sha256: str
    byte_length: int
    retained: bool
    collected_at: str | None
    imported_at: str

    def __post_init__(self) -> None:
        if (
            self.envelope.source_ref is None
            or self.envelope.record_kind != "imported_artifact"
        ):
            raise ValueError("an imported artifact needs its actual source")
        if not isinstance(self.sha256, str) or not re.fullmatch(
            r"[a-f0-9]{64}", self.sha256
        ):
            raise ValueError("expected a lowercase SHA-256 digest")
        if type(self.byte_length) is not int or self.byte_length < 0:
            raise ValueError("expected a nonnegative byte length")
        if type(self.retained) is not bool:
            raise ValueError("retain_original must be boolean")
        _check_time(self.imported_at)
        if self.collected_at is not None:
            _check_time(self.collected_at)

    def to_dict(self) -> dict:
        return {
            "evidence_envelope": self.envelope.to_dict(),
            "sha256": self.sha256,
            "byte_length": self.byte_length,
            "retained": self.retained,
            "collected_at": self.collected_at,
            "imported_at": self.imported_at,
        }


def _check_time(value: str) -> None:
    if not isinstance(value, str) or datetime.fromisoformat(value).tzinfo is None:
        raise ValueError("expected an ISO 8601 timestamp with offset")


def _json(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _consume(
    chunks: Iterable[bytes], length: int, sha256: str, blob: sqlite3.Blob | None = None
) -> None:
    digest = hashlib.sha256()
    size = 0
    for chunk in chunks:
        if type(chunk) is not bytes:
            raise TypeError("artifact chunks must be bytes")
        size += len(chunk)
        if size > length:
            raise ValueError("submitted artifact length mismatch")
        digest.update(chunk)
        if blob is not None:
            blob.write(chunk)
    if size != length or digest.hexdigest() != sha256:
        raise ValueError("submitted artifact length or sha256 mismatch")


class ImportedEvidenceStore:
    def __init__(self, directory: str | Path):
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / "imported-evidence.sqlite3"
        with closing(self._connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS artifacts (
                citation TEXT NOT NULL UNIQUE, metadata TEXT NOT NULL, checksum TEXT NOT NULL, original BLOB
            )""")

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path)
        db.execute("PRAGMA synchronous = EXTRA")
        return db

    def import_artifact(
        self,
        chunks: Iterable[bytes],
        *,
        producer_package: str,
        source_ref: str,
        source_record_id: str,
        expected_sha256: str,
        expected_length: int,
        retain_original: bool = False,
        references: tuple[EvidenceRef, ...] = (),
        collected_at: str | None = None,
        observation_id: str | None = None,
        run_id: str | None = None,
        action_id: str | None = None,
    ) -> EvidenceRef:
        envelope = CrossPackageEnvelope(
            producer_package=producer_package,
            source_ref=source_ref,
            record_kind="imported_artifact",
            record_id=source_record_id,
            observation_id=observation_id,
            references=references,
            run_id=run_id,
            action_id=action_id,
        )
        ref = envelope.citation
        record = ImportedArtifact(
            envelope,
            expected_sha256,
            expected_length,
            retain_original,
            collected_at,
            datetime.now(UTC).isoformat(),
        )
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            key = _json(ref.to_dict())
            prior = self._lookup(db, ref)
            if prior is not None:
                _consume(chunks, expected_length, expected_sha256)
                stored, _ = prior
                if stored != replace(record, imported_at=stored.imported_at):
                    raise EvidenceCollision(
                        "citation already committed with different evidence"
                    )
                return ref
            metadata = _json(record.to_dict())
            checksum = hashlib.sha256(metadata.encode()).hexdigest()
            row = db.execute(
                """INSERT INTO artifacts (citation, metadata, checksum, original) VALUES (?, ?, ?,
                CASE WHEN ? THEN zeroblob(?) ELSE NULL END)""",
                (key, metadata, checksum, retain_original, expected_length),
            )
            writer = (
                db.blobopen("artifacts", "original", row.lastrowid)
                if retain_original
                else nullcontext(None)
            )
            with writer as blob:
                _consume(chunks, expected_length, expected_sha256, blob)
        return ref

    @staticmethod
    def _lookup(
        db: sqlite3.Connection, ref: EvidenceRef, *, original: bool = False
    ) -> tuple[ImportedArtifact, bytes | None] | None:
        row = db.execute(
            """SELECT rowid, metadata, checksum, typeof(original), length(original)
                            FROM artifacts WHERE citation = ?""",
            (_json(ref.to_dict()),),
        ).fetchone()
        if row is None:
            return None
        rowid, metadata, checksum, storage_type, length = row
        if (
            not isinstance(metadata, str)
            or hashlib.sha256(metadata.encode()).hexdigest() != checksum
        ):
            raise ValueError("stored metadata integrity mismatch")
        fields = json.loads(metadata)
        envelope = CrossPackageEnvelope.from_dict(fields.pop("evidence_envelope"))
        record = ImportedArtifact(envelope=envelope, **fields)
        if envelope.citation != ref:
            raise ValueError("stored citation integrity mismatch")
        if not record.retained:
            if storage_type != "null":
                raise ValueError("stored retention integrity mismatch")
            return record, None
        if storage_type != "blob" or length != record.byte_length:
            raise ValueError("stored artifact length integrity mismatch")
        with db.blobopen("artifacts", "original", rowid, readonly=True) as blob:
            if original:
                body = blob.read()
                digest = hashlib.sha256(body)
            else:
                body = None
                digest = hashlib.sha256()
                while chunk := blob.read(65536):
                    digest.update(chunk)
        if digest.hexdigest() != record.sha256:
            raise ValueError("stored artifact digest integrity mismatch")
        return record, body

    def _read(
        self, ref: EvidenceRef, *, original: bool = False
    ) -> tuple[ImportedArtifact, bytes | None]:
        with closing(self._connect()) as db:
            db.execute(
                "BEGIN"
            )  # metadata and original must come from the same snapshot
            result = self._lookup(db, ref, original=original)
        if result is None:
            raise KeyError(ref)
        return result

    def read(self, ref: EvidenceRef) -> ImportedArtifact:
        """Verify metadata and retained content; return metadata only."""
        record, _ = self._read(ref)
        return record

    def read_original(self, ref: EvidenceRef) -> bytes:
        """Explicit local access to approved, retained and verified bytes."""
        _, body = self._read(ref, original=True)
        if body is None:
            raise PermissionError("original was not retained")
        return body
