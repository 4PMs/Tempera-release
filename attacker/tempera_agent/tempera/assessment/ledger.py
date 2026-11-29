"""Local, transactional point-in-time accounting for one operation directory."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import tempfile
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from tempera.assessment.output_paths import local_assessment_database, local_output_path
from tempera.evidence.envelope import (
    CrossPackageEnvelope,
    EvidenceRef,
    validate_envelope_consistency,
)
from tempera.evidence.imported_store import ImportedArtifact, ImportedEvidenceStore
from tempera.roe_rs.core.sensitive_type import SAFE_REDACTION_MARKERS
from tempera.state.http_action import HttpActionPayload
from tempera.state.operation import OperationPlan


@dataclass(frozen=True)
class Finding:
    finding_id: str
    result_id: str
    status: str


@dataclass(frozen=True)
class AssessmentResult:
    result_id: str
    ref: EvidenceRef
    outcome: str
    artifact: ImportedArtifact | None = None
    method: str | None = None
    url: str | None = None
    action_id: str | None = None
    action_digest: str | None = None
    status_code: int | None = None
    filter_status: str | None = None

    @classmethod
    def _from_row(cls, row):
        details = json.loads(row["details"])
        raw = details.pop("artifact", None)
        artifact = None
        if raw is not None:
            envelope = CrossPackageEnvelope.from_dict(raw.pop("evidence_envelope"))
            artifact = ImportedArtifact(envelope=envelope, **raw)
        return cls(
            row["result_id"],
            EvidenceRef.from_dict(json.loads(row["ref"])),
            row["outcome"],
            artifact=artifact,
            **details,
        )


def _wire_details(directory: Path, ref: EvidenceRef, method: str, url: str) -> dict:
    if ref != EvidenceRef(
        "tempera", "wire_effect", ref.record_id, directory.name
    ) or not re.fullmatch(r"event_[0-9]{4,}", ref.record_id):
        raise ValueError("invalid wire citation for this run")
    path = directory / "evidence" / f"{ref.record_id}.json"
    if path.resolve() != path or not path.is_file():
        raise ValueError("missing local committed event")
    record = json.loads(path.read_bytes())
    if not isinstance(record, dict):
        raise ValueError("malformed wire event")  # noqa: TRY004 - invalid persisted data
    env = validate_envelope_consistency(record, expected_run_id=directory.name)
    if (
        env.version != 1
        or env.citation != ref
        or record.get("event_id") != ref.record_id
        or record.get("run_id", directory.name) != directory.name
        or env.domain != "http"
        or record.get("domain") != "http"
        or record.get("wire_attempted") is not True
        or not env.action_id
        or not re.fullmatch(r"[0-9a-f]{64}", env.action_digest or "")
    ):
        raise ValueError("wire event identity mismatch")
    # Approved operation reads have no extra query, headers, body or session.
    # Recompute the runtime payload digest rather than trusting two copied IDs.
    payload = HttpActionPayload(method=method, url=url).to_dict()
    encoded = json.dumps(
        payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    action = record.get("action")
    if (
        not isinstance(action, dict)
        or action.get("action_type") != "http_request"
        or action.get("action_id") != env.action_id
        or action.get("may_modify_state") is not False
        or any(action.get(k) != v for k, v in payload.items())
        or action.get("auth_profile_fingerprint") is not None
        or hashlib.sha256(encoded).hexdigest() != env.action_digest
    ):
        raise ValueError("wire action mismatch")
    request = record.get("request")
    if not isinstance(request, dict) or request.get("action_id") != env.action_id:
        raise ValueError("wire request action mismatch")
    for obj in (request, record.get("request_metadata")):
        if (
            not isinstance(obj, dict)
            or obj.get("method") != method
            or obj.get("url") != url
            or obj.get("action_id", env.action_id) != env.action_id
        ):
            raise ValueError("wire endpoint mismatch")
    response, meta = record.get("response"), record.get("response_metadata")
    if not isinstance(response, dict) or not isinstance(meta, dict):
        raise ValueError("missing wire response metadata")  # noqa: TRY004 - invalid persisted data
    status = response.get("status_code")
    if (
        (status is not None and (type(status) is not int or not 100 <= status <= 599))
        or type(meta.get("status_code")) is not type(status)
        or meta.get("status_code") != status
        or meta.get("error") != record.get("error")
    ):
        raise ValueError("inconsistent wire response metadata")
    # A stored marker describes the persisted view, not proof of filter invocation.
    preview = response.get("body_preview")
    if record.get("error") == "ROE-RS response filter failed":
        filtering = "filter_failed"
    elif isinstance(preview, str) and any(
        marker in preview for marker in SAFE_REDACTION_MARKERS
    ):
        filtering = "mask_observed"
    else:
        filtering = "not_attested"
    return {
        "method": method,
        "url": url,
        "action_id": env.action_id,
        "action_digest": env.action_digest,
        "status_code": status,
        "filter_status": filtering,
    }


def _json(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


class AssessmentLedger:
    def __init__(self, directory: str | Path):
        self._vm_review = None
        self.directory = local_output_path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self._path = local_assessment_database(self.directory)
        with self._transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS operation (
                singleton INTEGER PRIMARY KEY CHECK(singleton=1), snapshot TEXT NOT NULL,
                reason TEXT, report BLOB)""")

            db.execute("""CREATE TABLE IF NOT EXISTS results (
                result_id TEXT PRIMARY KEY, ref TEXT NOT NULL UNIQUE,
                outcome TEXT NOT NULL, details TEXT NOT NULL)""")

            db.execute("""CREATE TABLE IF NOT EXISTS findings (
                finding_id TEXT PRIMARY KEY, result_id TEXT NOT NULL REFERENCES results(result_id),
                status TEXT NOT NULL)""")

    @contextmanager
    def _transaction(self, *, write=True, enable_wal=False):
        with closing(sqlite3.connect(self._path, timeout=30)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            if enable_wal and db.execute("PRAGMA journal_mode=WAL").fetchone()[0] != "wal":
                raise RuntimeError("could not enable durable local work checkpoints")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db

    def record_work_history(self, phase: str, work: dict) -> None:
        """Commit the current local-work view independently of final publication."""
        local_assessment_database(self.directory)
        # A hot rollback journal requires a writable reader. WAL keeps the last
        # committed checkpoint readable even if the next write is interrupted.
        with self._transaction(enable_wal=phase == "registered") as db:
            row = db.execute("SELECT reason FROM operation WHERE singleton=1").fetchone()
            if row is None or row["reason"] is not None:
                raise ValueError("work history requires an open operation")
            db.execute("""CREATE TABLE IF NOT EXISTS work_history (
                singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                phase TEXT NOT NULL, payload TEXT NOT NULL)""")
            db.execute("""INSERT INTO work_history VALUES(1, ?, ?)
                ON CONFLICT(singleton) DO UPDATE SET phase=excluded.phase, payload=excluded.payload""",
                       (phase, _json(work)))

    @staticmethod
    def republish(directory: Path | str) -> Path:
        directory = local_output_path(directory)
        path = local_assessment_database(directory)
        if not path.is_file():
            raise FileNotFoundError("no existing local assessment database")
        # mode=ro cannot create a missing DB even if it disappears after is_file.
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            row = db.execute(
                "SELECT report FROM operation WHERE singleton=1 AND reason IS NOT NULL"
            ).fetchone()
        if row is None or not isinstance(row[0], bytes):
            raise ValueError("operation has no committed report")
        return _publish(directory, row[0])

    def start(self, plan: OperationPlan | None) -> None:
        if plan is not None and type(plan) is not OperationPlan:
            raise TypeError("expected a validated OperationPlan")
        snapshot = _json(plan.to_dict() if plan is not None else None)
        with self._transaction() as db:
            row = db.execute("SELECT snapshot FROM operation").fetchone()
            if row is None:
                db.execute(
                    "INSERT INTO operation(singleton,snapshot) VALUES(1,?)", (snapshot,)
                )
            elif row["snapshot"] != snapshot:
                raise ValueError("operation plan snapshot differs")

    def status(self) -> str:
        with self._transaction(write=False) as db:
            row = db.execute("SELECT reason FROM operation").fetchone()
            if row is None:
                return "not_started"
            return "in_progress" if row["reason"] is None else "terminal"

    def snapshot(self) -> dict | None:
        """Return a fresh copy of the pinned snapshot, or None for a legacy run."""
        with self._transaction(write=False) as db:
            row = db.execute("SELECT snapshot FROM operation").fetchone()
            if row is None:
                raise ValueError("operation not started")
            return json.loads(row["snapshot"])

    def terminal_reason(self) -> str | None:
        with self._transaction(write=False) as db:
            row = db.execute("SELECT reason FROM operation").fetchone()
            return row["reason"] if row else None

    @staticmethod
    def _open_snapshot(db):
        row = db.execute("SELECT snapshot, reason FROM operation").fetchone()
        if row is None or row["reason"] is not None:
            raise ValueError("operation not started or already closed")
        plan = json.loads(row["snapshot"])
        if plan is None:
            raise ValueError("legacy operation has no approved snapshot")
        return plan

    @staticmethod
    def _record(db, ref, outcome, details) -> AssessmentResult:
        key, payload = _json(ref.to_dict()), _json(details)
        row = db.execute("SELECT * FROM results WHERE ref=?", (key,)).fetchone()
        if row is None:
            db.execute(
                "INSERT INTO results VALUES (?,?,?,?)",
                (uuid4().hex, key, outcome, payload),
            )
            row = db.execute("SELECT * FROM results WHERE ref=?", (key,)).fetchone()
        elif row["outcome"] != outcome or row["details"] != payload:
            raise ValueError("evidence conflicts with immutable result")
        return AssessmentResult._from_row(row)

    def bind_artifact(
        self, store: ImportedEvidenceStore, ref: EvidenceRef
    ) -> AssessmentResult:
        with self._transaction() as db:
            plan = self._open_snapshot(db)
            if (
                ref.record_kind != "imported_artifact"
                or ref.to_dict() not in plan["artifacts"]
            ):
                raise ValueError("artifact not in approved snapshot")
            record = store.read(ref)
            return self._record(
                db, ref, "integrity_verified", {"artifact": record.to_dict()}
            )

    def record_wire(
        self, ref: EvidenceRef, *, method: str, url: str
    ) -> AssessmentResult:
        with self._transaction() as db:
            plan = self._open_snapshot(db)
            if {"method": method, "url": url} not in plan["http_reads"]:
                raise ValueError("endpoint not in approved snapshot")
            details = _wire_details(self.directory, ref, method, url)
            return self._record(db, ref, "wire_attempted", details)

    @staticmethod
    def _results(db):
        return tuple(
            AssessmentResult._from_row(row)
            for row in db.execute("SELECT * FROM results ORDER BY rowid")
        )

    def results(self) -> tuple[AssessmentResult, ...]:
        with self._transaction(write=False) as db:
            return self._results(db)

    def create_finding(self, result_id: str) -> Finding:
        finding = Finding(uuid4().hex, result_id, "open")
        with self._transaction() as db:
            if not db.execute(
                "SELECT 1 FROM results WHERE result_id=?", (result_id,)
            ).fetchone():
                raise KeyError(result_id)
            db.execute(
                "INSERT INTO findings VALUES (?,?,?)",
                (finding.finding_id, result_id, finding.status),
            )
        return finding

    def set_finding_status(self, finding_id: str, status: str) -> Finding:
        if status not in {"open", "fixed", "false_positive", "duplicate"}:
            raise ValueError("unknown finding status")
        with self._transaction() as db:
            if not db.execute(
                "UPDATE findings SET status=? WHERE finding_id=?", (status, finding_id)
            ).rowcount:
                raise KeyError(finding_id)
            return Finding(
                **db.execute(
                    "SELECT * FROM findings WHERE finding_id=?", (finding_id,)
                ).fetchone()
            )

    @staticmethod
    def _findings(db):
        return tuple(
            Finding(**row)
            for row in db.execute("SELECT * FROM findings ORDER BY rowid")
        )

    def findings(self) -> tuple[Finding, ...]:
        with self._transaction(write=False) as db:
            return self._findings(db)

    def _capture_vm_review(self, review, pre_report, **options) -> None:
        """Verify the in-memory handoff against this operation, never its work file."""
        from tempera.assessment.vm_records import pinned_review

        self._vm_review = pinned_review(review, pre_report, self.snapshot(), **options)

    def finish(self, reason: str, *, base_report: str = "") -> Path:
        """Freeze once in SQLite; recover publication using only the committed bytes."""
        if reason not in {"completed", "cancelled", "deadline_exceeded", "error"}:
            raise ValueError("unknown termination reason")
        with self._transaction() as db:
            row = db.execute("SELECT snapshot, report FROM operation").fetchone()
            if row is None:
                raise ValueError("operation not started")
            payload = row["report"]
            if payload is None:
                plan = json.loads(row["snapshot"])
                if plan is None:
                    # Match the native text-mode bytes written by legacy save_report.
                    payload = base_report.replace("\n", os.linesep).encode("utf-8")
                else:
                    from tempera.report.report_writer import render_assessment_report

                    report = render_assessment_report(
                        operation_id=self.directory.name,
                        plan=plan,
                        results=self._results(db),
                        findings=self._findings(db),
                        reason=reason,
                        base_report=base_report,
                    )
                    payload = report.encode("utf-8")
                if self._vm_review is not None and reason == "completed":
                    from tempera.assessment.vm_records import freeze_review

                    freeze_review(db, self.directory.name, plan, self._vm_review)
                db.execute("UPDATE operation SET reason=?, report=?", (reason, payload))
        return _publish(self.directory, payload)


def _publish(directory: Path, payload: bytes) -> Path:
    path = local_output_path(directory / "report.txt")

    def verify_existing():
        if path.is_symlink() or not path.is_file() or path.read_bytes() != payload:
            raise FileExistsError("report.txt already contains a different report")
        return path

    if os.path.lexists(path):
        return verify_existing()
    # Never open the public name for writing. A crash leaves either no report
    # or the complete fsynced file. A competing publisher cannot replace it.
    with tempfile.NamedTemporaryFile(
        dir=directory, prefix=".report-", delete=False
    ) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            stream.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        try:
            os.link(temporary, path)
        except FileExistsError:
            return verify_existing()
        return path
    finally:
        temporary.unlink(missing_ok=True)
