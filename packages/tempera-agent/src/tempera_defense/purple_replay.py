"""Version-bound offline defense replay attached to an ARTEX Finding.

The evaluator receives saved target and control logs. Only hashes and
value-free evaluation results are retained; this does not run a live attack.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from tempera.db.tasks import TaskStore
from tempera_defense.defense_eval import evaluate


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _schema(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS finding_defense_replays (
        id INTEGER PRIMARY KEY, finding_id INTEGER NOT NULL REFERENCES finding_records(id),
        evidence_version INTEGER NOT NULL, rule_sha256 TEXT NOT NULL,
        target_sha256 TEXT NOT NULL, control_sha256 TEXT NOT NULL,
        result_json TEXT NOT NULL, notes TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""")


def _finding_version(db, finding_id: int, expected: int) -> None:
    finding = db.execute(
        "SELECT evidence_version FROM finding_records WHERE id=?", (finding_id,)
    ).fetchone()
    if finding is None:
        raise ValueError("해당 Finding을 찾을 수 없습니다")
    if not db.execute(
        "SELECT 1 FROM finding_evidence WHERE finding_id=? LIMIT 1", (finding_id,)
    ).fetchone():
        raise ValueError("근거가 없는 Finding은 방어 재현에 사용할 수 없습니다")
    if finding["evidence_version"] != expected:
        raise ValueError("Finding 근거가 재현 전에 변경되었습니다")


def replay(run_dir: Path, finding_id: int, rule: bytes, target_logs: bytes,
           control_logs: bytes, *, expected_evidence_version: int,
           notes: str = "") -> dict:
    if type(finding_id) is not int or finding_id < 1 or type(expected_evidence_version) is not int:
        raise ValueError("Finding ID와 근거 버전은 올바른 정수여야 합니다")
    if not all(isinstance(value, bytes) for value in (rule, target_logs, control_logs)):
        raise ValueError("재현 규칙과 대상·대조 로그는 바이트 형식이어야 합니다")
    if not isinstance(notes, str) or len(notes) > 4000:
        raise ValueError("재현 메모리가 허용 길이를 초과했습니다")
    store = TaskStore(Path(run_dir) / "tasks.sqlite3")
    with store._connect(write=False) as db:
        _finding_version(db, finding_id, expected_evidence_version)
    result = evaluate(rule, target_logs, control_logs)
    with store._connect() as db:
        _schema(db)
        _finding_version(db, finding_id, expected_evidence_version)
        replay_id = db.execute(
            "INSERT INTO finding_defense_replays(finding_id,evidence_version,rule_sha256,"
            "target_sha256,control_sha256,result_json,notes) VALUES(?,?,?,?,?,?,?)",
            (finding_id, expected_evidence_version, _sha(rule), _sha(target_logs),
             _sha(control_logs), json.dumps(result, ensure_ascii=False), notes.strip()),
        ).lastrowid
    return {"id": replay_id, "finding_id": finding_id, "evidence_version": expected_evidence_version,
            "rule_sha256": _sha(rule), "target_sha256": _sha(target_logs),
            "control_sha256": _sha(control_logs), "result": result, "state": "current"}


def list_replays(run_dir: Path, finding_id: int) -> list[dict]:
    store = TaskStore(Path(run_dir) / "tasks.sqlite3", readonly=True)
    with store._connect(write=False) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                          "AND name='finding_defense_replays'").fetchone():
            return []
        finding = db.execute("SELECT evidence_version FROM finding_records WHERE id=?",
                             (finding_id,)).fetchone()
        if finding is None:
            raise ValueError("해당 Finding을 찾을 수 없습니다")
        rows = db.execute("SELECT * FROM finding_defense_replays WHERE finding_id=? ORDER BY id",
                          (finding_id,))
        output = []
        for row in rows:
            item = dict(row)
            item["result"] = json.loads(item.pop("result_json"))
            item["state"] = ("current" if row["evidence_version"] == finding["evidence_version"]
                             else "stale")
            output.append(item)
        return output


def compare_replays(run_dir: Path, finding_id: int, before_id: int, after_id: int) -> dict:
    """Compare two rule evaluations on the same Finding version and input logs."""
    if any(type(value) is not int or value < 1 for value in
           (finding_id, before_id, after_id)) or before_id == after_id:
        raise ValueError("서로 다른 재현 ID와 올바른 Finding ID가 필요합니다")
    replays = {item["id"]: item for item in list_replays(run_dir, finding_id)}
    before, after = replays.get(before_id), replays.get(after_id)
    if before is None or after is None:
        raise ValueError("두 재현 결과는 같은 Finding에 속해야 합니다")
    if (before["state"] != "current" or after["state"] != "current"
            or before["evidence_version"] != after["evidence_version"]
            or before["target_sha256"] != after["target_sha256"]
            or before["control_sha256"] != after["control_sha256"]):
        raise ValueError("두 재현 결과는 동일한 최신 근거와 입력 로그를 사용해야 합니다")
    old, new = before["result"], after["result"]
    old_target, new_target = old["target"]["matched"], new["target"]["matched"]
    old_control, new_control = old["control"]["matched"], new["control"]["matched"]
    if old["verdict"] == "inconclusive" or new["verdict"] == "inconclusive":
        change = "inconclusive"
    elif new_target >= old_target and new_control <= old_control:
        change = ("improved" if new_target > old_target or new_control < old_control
                  else "unchanged")
    elif new_target <= old_target and new_control >= old_control:
        change = "regressed"
    else:
        change = "mixed"
    return {"finding_id": finding_id, "before_id": before_id, "after_id": after_id,
            "evidence_version": before["evidence_version"], "change": change,
            "target_matches_before": old_target, "target_matches_after": new_target,
            "control_matches_before": old_control, "control_matches_after": new_control,
            "before_verdict": old["verdict"], "after_verdict": new["verdict"]}
