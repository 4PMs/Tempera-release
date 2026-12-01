"""Render an ARTEX task report from persisted assets and findings.

Source: artex_kor@556495c52ce724f02858b02d0efd61af93dcac1b,
report/report.go (GNU AGPL v3).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from tempera.db.assets import AssetStore
from tempera.db.tasks import TaskStore
from tempera.evidence.store import EvidenceStore

_SEVERITY_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3, "": 4}


@dataclass(frozen=True)
class Input:
    title: str
    goal: str
    generated_at: datetime
    asset_counts: dict[str, int]
    findings: tuple[dict, ...] = ()


def _nz(value: str | None, default: str) -> str:
    return value if isinstance(value, str) and value.strip() else default


def markdown(source: Input) -> str:
    """Match the Go report's summary, severity order and empty-finding wording."""
    lines = [
        f"# 침투 테스트 보고서: {_nz(source.title, '이름 없는 작업')}",
        "",
        f"- **작업 목표**: {_nz(source.goal, '(지정되지 않음)')}",
        f"- **생성 시각**: {source.generated_at:%Y-%m-%d %H:%M:%S}",
        "",
        "## 요약",
        "",
        f"- 확인된 취약점: **{len(source.findings)}**건",
        "- 자산: " + ", ".join(
            f"{kind} {source.asset_counts[kind]}" for kind in sorted(source.asset_counts)
        ),
        "",
        "## 취약점",
        "",
    ]
    if not source.findings:
        lines.extend(["_이번에 확인된 취약점이 없습니다._", ""])
    else:
        findings = sorted(source.findings, key=lambda item: _SEVERITY_RANK.get(
            item.get("severity", ""), 4,
        ))
        for number, finding in enumerate(findings, 1):
            severity = _nz(finding.get("severity"), "info").upper()
            name = _nz(finding.get("name"), _nz(finding.get("vulnclass"), "미분류"))
            lines.extend([
                f"### {number}. [{severity}] {name}", "",
                _nz(finding.get("summary"), ""), "",
            ])
            poc = finding.get("poc")
            if isinstance(poc, str) and poc:
                lines.extend(["**PoC / 증거:**", "", "```", poc, "```", ""])
    return "\n".join(lines) + "\n"


def publish(run_dir: Path, task_id: int) -> Path:
    """Regenerate the deliverable from the committed task and finding stores."""
    directory = Path(run_dir)
    database = directory / "tasks.sqlite3"
    if not database.is_file():
        raise ValueError("ARTEX task database not found")
    tasks = TaskStore(database, readonly=True)
    task = tasks.show(task_id)
    counts: dict[str, int] = {}
    for asset in AssetStore(tasks).task_assets(task_id):
        kind = asset["kind"]
        counts[kind] = counts.get(kind, 0) + 1
    findings = EvidenceStore(directory / "evidence", tasks).list_findings(task_id)
    report = directory / "report.md"
    report.write_text(markdown(Input(
        task["description"], task["goal"], datetime.now().astimezone(),
        counts, tuple(findings),
    )), encoding="utf-8")
    return report
