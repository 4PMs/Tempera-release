"""Finding-bound persistence for held-out closed-loop evaluations."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from tempera.db.tasks import TaskStore
from tempera_defense.closed_loop import evaluate


def _schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS finding_closed_loop_evaluations (
        id INTEGER PRIMARY KEY, finding_id INTEGER NOT NULL REFERENCES finding_records(id),
        evidence_version INTEGER NOT NULL, input_sha256 TEXT NOT NULL,
        result_json TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(finding_id,evidence_version,input_sha256)
    )""")


def _change(result: dict) -> str:
    before = result["evaluation_comparison"]["baseline"]
    after = result["evaluation_comparison"]["candidate"]
    if after["unknown_attack"] or after["unknown_benign"]:
        return "insufficient_data"
    before_recall, after_recall = before["recall"], after["recall"]
    before_fpr, after_fpr = before["false_positive_rate"], after["false_positive_rate"]
    if None in (before_recall, after_recall, before_fpr, after_fpr):
        return "insufficient_data"
    if after_recall >= before_recall and after_fpr <= before_fpr:
        return "improved" if (after_recall > before_recall or after_fpr < before_fpr) else "unchanged"
    if after_recall <= before_recall and after_fpr >= before_fpr:
        return "regressed"
    return "mixed"


def evaluate_for_finding(run_dir: Path, finding_id: int, evidence_version: int,
                         data: dict) -> dict:
    if type(finding_id) is not int or finding_id < 1 or type(evidence_version) is not int:
        raise ValueError("Finding ID와 근거 버전은 정수여야 합니다")
    if not isinstance(data, dict) or data.get("finding_id", finding_id) != finding_id:
        raise ValueError("closed-loop 입력이 다른 Finding에 속합니다")
    store = TaskStore(Path(run_dir) / "tasks.sqlite3")
    with store._connect(write=False) as db:
        row = db.execute("SELECT evidence_version FROM finding_records WHERE id=?",
                         (finding_id,)).fetchone()
        if row is None or row[0] != evidence_version:
            raise ValueError("Finding 근거가 평가 전에 변경되었습니다")
        if not db.execute(
            "SELECT 1 FROM finding_evidence WHERE finding_id=? LIMIT 1", (finding_id,)
        ).fetchone():
            raise ValueError("근거가 없는 Finding은 closed-loop 평가에 사용할 수 없습니다")
        case_id = data.get("case_id", 0)
        if case_id:
            if not db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='defensive_cases'"
            ).fetchone():
                raise ValueError("연결된 방어 사례를 찾을 수 없습니다")
            case = db.execute(
                "SELECT finding_id,evidence_version FROM defensive_cases WHERE id=?",
                (case_id,),
            ).fetchone()
            if case is None or case["finding_id"] != finding_id:
                raise ValueError("closed-loop의 방어 사례가 Finding과 일치하지 않습니다")
            if case["evidence_version"] != evidence_version:
                raise ValueError("방어 사례의 근거 버전이 평가 버전과 다릅니다")
    encoded = json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")
    if len(encoded) > 2 * 1024 * 1024 + 64 * 1024:
        raise ValueError("closed-loop 입력이 허용 크기를 초과했습니다")
    digest = hashlib.sha256(encoded).hexdigest()
    result = evaluate({**data, "finding_id": finding_id})
    with store._connect() as db:
        _schema(db)
        row = db.execute("SELECT evidence_version FROM finding_records WHERE id=?",
                         (finding_id,)).fetchone()
        if row is None or row[0] != evidence_version:
            raise ValueError("Finding 근거가 평가 중 변경되었습니다")
        db.execute("INSERT OR IGNORE INTO finding_closed_loop_evaluations"
                   "(finding_id,evidence_version,input_sha256,result_json) VALUES(?,?,?,?)",
                   (finding_id, evidence_version, digest,
                    json.dumps(result, ensure_ascii=False)))
        record = db.execute("SELECT id,created_at FROM finding_closed_loop_evaluations "
                            "WHERE finding_id=? AND evidence_version=? AND input_sha256=?",
                            (finding_id, evidence_version, digest)).fetchone()
    return {"id": record["id"], "finding_id": finding_id,
            "evidence_version": evidence_version, "input_sha256": digest,
            "created_at": record["created_at"], "state": "current",
            "change": _change(result), "result": result}


def list_evaluations(run_dir: Path, finding_id: int) -> list[dict]:
    store = TaskStore(Path(run_dir) / "tasks.sqlite3", readonly=True)
    with store._connect(write=False) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                          "AND name='finding_closed_loop_evaluations'").fetchone():
            return []
        finding = db.execute("SELECT evidence_version FROM finding_records WHERE id=?",
                             (finding_id,)).fetchone()
        if finding is None:
            raise ValueError("해당 Finding을 찾을 수 없습니다")
        result = []
        for row in db.execute("SELECT * FROM finding_closed_loop_evaluations WHERE finding_id=? "
                              "ORDER BY id", (finding_id,)):
            item = dict(row)
            item["result"] = json.loads(item.pop("result_json"))
            item["state"] = ("current" if item["evidence_version"] == finding[0] else "stale")
            item["change"] = _change(item["result"])
            result.append(item)
        return result
