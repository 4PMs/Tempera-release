"""Value-free defensive report joining Finding, cases, evaluations and evidence."""
from __future__ import annotations

import json
from pathlib import Path

from tempera.db.tasks import TaskStore
from tempera.evidence.store import EvidenceStore
from tempera_defense.closed_loop_store import list_evaluations
from tempera_defense.defensive_cases import list_cases


def build_report(run_dir: Path, finding_id: int) -> dict:
    if type(finding_id) is not int or finding_id < 1:
        raise ValueError("Finding ID는 양의 정수여야 합니다")
    directory = Path(run_dir)
    database = directory / "tasks.sqlite3"
    if not database.is_file():
        raise ValueError("작업공간에 task 데이터베이스가 없습니다")
    tasks = TaskStore(database, readonly=True)
    finding = EvidenceStore(directory / "evidence", tasks).show_finding(finding_id)
    cases = list_cases(directory, finding_id)
    evaluations = list_evaluations(directory, finding_id)
    return {
        "kind": "defensive_report",
        "finding": {
            "id": finding["id"],
            "name": finding["name"],
            "severity": finding["severity"],
            "summary": finding["summary"],
            "evidence_version": finding["evidence_version"],
            "evidence": [
                {"sha256": item["sha256"], "role": item["role"]}
                for item in finding["evidence"]
            ],
        },
        "defensive_cases": [
            {
                "id": item["id"],
                "name": item["name"],
                "stages": item["stages"],
                "required_fields": item["required_fields"],
                "rule_sha256": item["rule_sha256"],
                "evidence_version": item["evidence_version"],
                "state": item["state"],
            }
            for item in cases
        ],
        "closed_loop": [
            {
                "id": item["id"],
                "evidence_version": item["evidence_version"],
                "input_sha256": item["input_sha256"],
                "change": item["change"],
                "state": item["state"],
                "comparison": item["result"]["evaluation_comparison"],
                "priorities": item["result"]["next_validation_priorities"],
            }
            for item in evaluations
        ],
    }


def write_report(run_dir: Path, finding_id: int, output: Path | None = None) -> Path:
    report_path = Path(output) if output is not None else Path(run_dir) / "defensive-report.json"
    if report_path.exists():
        raise ValueError("방어 보고서 출력 파일이 이미 존재합니다")
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(build_report(run_dir, finding_id), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return report_path
