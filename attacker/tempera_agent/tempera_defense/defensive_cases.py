"""Finding-bound defensive cases and bounded detection-rule evaluations."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from tempera.db.tasks import TaskStore
from tempera_defense.defense_eval import evaluate

MAX_NAME = 120
MAX_STAGES = 16
MAX_FIELDS = 64


def _sha(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _schema(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS defensive_cases (
        id INTEGER PRIMARY KEY,
        finding_id INTEGER NOT NULL REFERENCES finding_records(id),
        evidence_version INTEGER NOT NULL,
        name TEXT NOT NULL,
        stages_json TEXT NOT NULL,
        required_fields_json TEXT NOT NULL,
        rule BLOB NOT NULL,
        rule_sha256 TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS defensive_case_evaluations (
        id INTEGER PRIMARY KEY,
        case_id INTEGER NOT NULL REFERENCES defensive_cases(id),
        finding_id INTEGER NOT NULL REFERENCES finding_records(id),
        evidence_version INTEGER NOT NULL,
        target_sha256 TEXT NOT NULL,
        control_sha256 TEXT NOT NULL,
        result_json TEXT NOT NULL,
        classification TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(case_id, evidence_version, target_sha256, control_sha256)
    )""")


def _finding_version(db, finding_id: int, expected: int | None = None) -> int:
    row = db.execute(
        "SELECT evidence_version FROM finding_records WHERE id=?", (finding_id,)
    ).fetchone()
    if row is None:
        raise ValueError("해당 Finding을 찾을 수 없습니다")
    if not db.execute(
        "SELECT 1 FROM finding_evidence WHERE finding_id=? LIMIT 1", (finding_id,)
    ).fetchone():
        raise ValueError("근거가 없는 Finding은 방어 사례에 사용할 수 없습니다")
    version = row["evidence_version"]
    if expected is not None and version != expected:
        raise ValueError("Finding 근거 버전이 현재 값과 일치하지 않습니다")
    return version


def _validate_metadata(name: str, stages: list[str], required_fields: list[str]) -> None:
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= MAX_NAME:
        raise ValueError("방어 사례 이름은 1~120자여야 합니다")
    if (not isinstance(stages, list) or not 1 <= len(stages) <= MAX_STAGES
            or any(not isinstance(item, str) or not 1 <= len(item.strip()) <= 120
                   for item in stages)):
        raise ValueError("방어 사례 단계는 1~16개의 문자열이어야 합니다")
    if (not isinstance(required_fields, list) or len(required_fields) > MAX_FIELDS
            or any(not isinstance(item, str) or not 1 <= len(item.strip()) <= 128
                   for item in required_fields)):
        raise ValueError("필수 로그 필드는 최대 64개의 문자열이어야 합니다")


def create_case(run_dir: Path, finding_id: int, name: str, stages: list[str],
                rule: bytes, *, required_fields: list[str] | None = None) -> dict:
    if type(finding_id) is not int or finding_id < 1:
        raise ValueError("Finding ID는 양의 정수여야 합니다")
    if not isinstance(rule, bytes) or not rule:
        raise ValueError("탐지 규칙은 비어 있지 않은 바이트여야 합니다")
    required_fields = [] if required_fields is None else required_fields
    _validate_metadata(name, stages, required_fields)
    try:
        evaluate(rule, b"[]", b"[]")
    except (ValueError, UnicodeError):
        raise ValueError("탐지 규칙이 올바르지 않습니다") from None

    store = TaskStore(Path(run_dir) / "tasks.sqlite3")
    with store._connect() as db:
        _schema(db)
        version = _finding_version(db, finding_id)
        case_id = db.execute(
            "INSERT INTO defensive_cases(finding_id,evidence_version,name,stages_json,"
            "required_fields_json,rule,rule_sha256) VALUES(?,?,?,?,?,?,?)",
            (finding_id, version, name.strip(), json.dumps(stages, ensure_ascii=False),
             json.dumps(required_fields, ensure_ascii=False), rule, _sha(rule)),
        ).lastrowid
    return {
        "id": case_id, "finding_id": finding_id, "evidence_version": version,
        "name": name.strip(), "stages": stages, "required_fields": required_fields,
        "rule_sha256": _sha(rule), "state": "current",
    }


def evaluate_case(run_dir: Path, case_id: int, target_logs: bytes,
                  control_logs: bytes, *, expected_evidence_version: int | None = None) -> dict:
    if type(case_id) is not int or case_id < 1:
        raise ValueError("방어 사례 ID는 양의 정수여야 합니다")
    if not isinstance(target_logs, bytes) or not isinstance(control_logs, bytes):
        raise ValueError("대상 로그와 대조 로그는 바이트 형식이어야 합니다")
    store = TaskStore(Path(run_dir) / "tasks.sqlite3")
    with store._connect(write=False) as db:
        _schema(db)
        case = db.execute("SELECT * FROM defensive_cases WHERE id=?", (case_id,)).fetchone()
        if case is None:
            raise ValueError("해당 방어 사례를 찾을 수 없습니다")
        version = _finding_version(db, case["finding_id"], expected_evidence_version)
        if version != case["evidence_version"]:
            raise ValueError("방어 사례의 근거 버전이 오래되었습니다")
        rule = bytes(case["rule"])
    try:
        result = evaluate(rule, target_logs, control_logs)
    except (ValueError, UnicodeError):
        raise ValueError("대상 또는 대조 로그를 평가할 수 없습니다") from None
    classification = (
        "insufficient_data" if result["verdict"] == "inconclusive"
        else "detection_gap" if result["target"]["missed"] or result["control"]["matched"]
        else "detected"
    )
    target_sha, control_sha = _sha(target_logs), _sha(control_logs)
    with store._connect() as db:
        _schema(db)
        _finding_version(db, case["finding_id"], version)
        db.execute(
            "INSERT OR IGNORE INTO defensive_case_evaluations"
            "(case_id,finding_id,evidence_version,target_sha256,control_sha256,"
            "result_json,classification) VALUES(?,?,?,?,?,?,?)",
            (case_id, case["finding_id"], version, target_sha, control_sha,
             json.dumps(result, ensure_ascii=False), classification),
        )
        row = db.execute(
            "SELECT id,created_at FROM defensive_case_evaluations "
            "WHERE case_id=? AND evidence_version=? AND target_sha256=? AND control_sha256=?",
            (case_id, version, target_sha, control_sha),
        ).fetchone()
    return {
        "id": row["id"], "case_id": case_id, "finding_id": case["finding_id"],
        "evidence_version": version, "target_sha256": target_sha,
        "control_sha256": control_sha, "classification": classification,
        "state": "current", "result": result, "created_at": row["created_at"],
    }


def list_cases(run_dir: Path, finding_id: int) -> list[dict]:
    store = TaskStore(Path(run_dir) / "tasks.sqlite3", readonly=True)
    with store._connect(write=False) as db:
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='defensive_cases'"
        ).fetchone():
            return []
        current = _finding_version(db, finding_id)
        rows = db.execute(
            "SELECT id,finding_id,evidence_version,name,stages_json,"
            "required_fields_json,rule_sha256,created_at FROM defensive_cases "
            "WHERE finding_id=? ORDER BY id", (finding_id,)
        )
        return [{
            **dict(row),
            "stages": json.loads(row["stages_json"]),
            "required_fields": json.loads(row["required_fields_json"]),
            "state": "current" if row["evidence_version"] == current else "stale",
        } for row in rows]
