"""The harness that lets a model draft the prose of a report without letting it make the report up.

A draft is a suggestion the author applies or throws away, never a write. The model sees only facts the Run recorded (the finding's weakness,
score, steps, evidence, the Run's counts), is told to say what is missing instead of filling it in, and its answer is checked against
those facts: a URL, CWE, ATT&CK or CVE id that is not in what it was given is reported as a warning next to the draft. A field filled by a
draft stays marked as AI-written (`ai_drafts`) until a person reviews it, and a report with such a field cannot be finished.
"""
from __future__ import annotations

import json
import re
from typing import Any

from services.console.reporting import report as report_logic
from services.console.reporting.report import ReportDoc, Finding

DRAFT_LIMIT = 4000
# field -> (what to write, rough length). The finding fields mirror SysReptor's; the executive summary is the report's own.
FIELD_BRIEF: dict[str, tuple[str, str]] = {
    "executive_summary": ("경영진이 읽는 요약. 비전문가가 이해하도록 쓰고, 다음 네 개의 `### 소제목` 구간으로 나눈다: 시험 개요(대상·기간·목표), 수행 내용(에이전트가 한 일), 결과(확인된 Finding의 수와 심각도, 관찰된 항목, 가장 중요한 위험), 한계와 권고(확인하지 못한 것과 다음 조치). 사실이 없는 구간은 `[확인 필요: …]` 한 줄로 둔다.", "구간마다 1~3문장"),
    "summary": ("취약점 개요. 이 Finding을 한 문단으로 요약한다. 무엇이 어디에서 어떻게 확인됐는지, 위험도는 어느 정도인지 쓴다.", "3~4문장"),
    "discovery_process": ("취약점 발견 과정. 에이전트가 어떤 순서와 방법으로 이 취약점을 발견했는지 설명한다. 제공된 단계·증거·기법만 사용한다.", "번호 목록 또는 문단"),
    "steps_to_reproduce": ("재현 조건 및 방법. 어떤 환경과 조건에서 취약점을 재현할 수 있는지 명시하고, 제공된 단계 목록을 번호 있는 목록으로 정리한다. 목록에 없는 단계를 만들지 않는다.", "번호 목록"),
    "description": ("기술 설명 및 PoC. 약점의 원인과 이 대상에서 확인된 동작을, 제공된 재현 단계와 증거에 근거해서 쓴다.", "문단 2~3개"),
    "impact": ("영향. 이 약점으로 공격자가 할 수 있는 일을 CVSS 지표(기밀성·무결성·가용성, 범위)에 맞춰 쓴다. 지표보다 큰 영향을 쓰지 않는다.", "문단 1~2개"),
    "derived_threats": ("파생 위협. 이 취약점으로 인해 발생할 수 있는 추가적인 보안 위협과 연쇄 공격 시나리오를 설명한다. CVSS와 ATT&CK 기법에 근거한다.", "목록 또는 문단"),
    "recommendation": ("대응 방안. 취약점 해결을 위한 구체적인 조치 방법을 우선순위 순으로 정리한다. 제공된 카탈로그 권고를 바탕으로 한다.", "목록 3~5개"),
    "security_config_guide": ("보안 설정 가이드. 실제 환경에서 어떻게 설정·배포해야 하는지, 코드나 설정 예시를 포함해 설명한다.", "목록 또는 코드 블록"),
    "roe_linkage": ("MITRE ATT&CK / ROE 연계. 이 Finding과 관련된 ATT&CK 기법 및 교전 규칙(ROE)과의 연관성을 설명한다. 제공된 기법 ID와 ROE 항목만 사용한다.", "문단 1~2개"),
}

SYSTEM = """당신은 침투 테스트(레드팀) 보고서의 한 항목을 초안으로 쓰는 보조 작성자입니다. 한국어 마크다운으로 씁니다.
규칙:
- 제공된 JSON의 사실만 씁니다. 제공되지 않은 URL, 호스트, 경로, 페이로드, 계정, CWE·CVE·ATT&CK 번호, 제품명, 버전을 만들지 않습니다.
- 심각도, CVSS 점수, 판정(확인됨/미도달)은 제공된 값 그대로이며 바꾸거나 더 높게 말하지 않습니다.
- 필요한 사실이 없으면 추측하지 말고 그 자리에 "[확인 필요: 무엇이 필요한지]"라고 씁니다.
- 자격 증명이나 세션 값이 보이면 "[redacted]"로 둡니다.
- 제목, 머리말, 인사말, 설명 없이 해당 항목의 본문만 출력합니다."""

_URL = re.compile(r"https?://[^\s)>\]\"'`]+")
_IDS = re.compile(r"\b(?:CWE-\d+|CVE-\d{4}-\d{4,}|T\d{4}(?:\.\d{3})?)\b")


def finding_facts(finding: Finding, scored: dict[str, Any], derived: dict[str, Any]) -> dict[str, Any]:
    actions = {row["action_id"]: row for row in derived["actions"] if row.get("action_id")}
    evidence = []
    for item in finding.evidence:
        if item.kind == "capture":
            evidence.append({"name": item.name, "caption": item.caption, "kind": "screenshot"})
            continue
        row = actions.get(item.action_id or "")
        evidence.append({"name": item.name, "caption": item.caption, "kind": "request", "request": " ".join(part for part in (row.get("method"), row.get("path")) if part) if row else None,
                         "status": row.get("status_code") if row else None, "sent": row.get("detail") if row else None})
    return {
        "title": finding.title, "run_verdict": finding.proof.model_dump(),
        "cwe": finding.cwe.model_dump(exclude_none=True) if finding.cwe else None, "owasp": finding.owasp.model_dump(exclude_none=True) if finding.owasp else None,
        "attack": [item.model_dump(exclude_none=True) for item in finding.attack],
        "cvss": {"vector": finding.cvss_vector or None, "score": scored.get("cvss_score"), "severity": scored.get("severity")},
        "affected_components": finding.affected_components, "steps": finding.steps_to_reproduce, "evidence": evidence, "catalog_recommendation": finding.recommendation,
        "already_written": {name: getattr(finding, name) for name in report_logic.AI_FIELDS if getattr(finding, name).strip()},
        "roe_categories": [item["name"] for item in derived.get("roe", {}).get("categories", [])],
    }


def report_facts(doc: ReportDoc, derived: dict[str, Any], closing: dict[str, Any] | None = None) -> dict[str, Any]:
    """What the summary may say. `closing` is the judge's closing report of the Run (what was done, what it observed, what it could not confirm)."""
    return {
        "closing_report": {"what_was_done": closing.get("what_was_done"), "observations": closing.get("findings") or [], "unresolved": closing.get("unresolved") or [], "cleanup": closing.get("cleanup") or []} if closing else None,
        "run": derived["run"], "targets": doc.scope.targets, "dates": {"start": doc.scope.start_date, "end": doc.scope.end_date}, "objective": doc.scope.objective,
        "severity_counts": derived["severity_counts"], "roe": {"compliant": derived["roe"]["compliant"], "violations": [item["name"] for item in derived["roe"]["categories"] if item.get("violations")]},
        "findings": [{"title": item.title, "cwe": item.cwe.id if item.cwe else None, "severity": report_logic.finding_severity(item.cvss_vector)[1], "affected_components": item.affected_components} for item in doc.findings],
        "not_reached": [item["id"] for item in derived["not_reached"]],
    }


def messages_for(field: str, facts: dict[str, Any]) -> list[dict[str, str]]:
    brief, length = FIELD_BRIEF[field]
    user = f"항목: {field}\n작성 지침: {brief}\n분량: {length}\n\n사실(JSON):\n{json.dumps(facts, ensure_ascii=False, default=str)[:12000]}"
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


EDIT_SYSTEM = """당신은 침투 테스트 보고서의 한 항목을 편집하는 보조 작성자입니다. 한국어 마크다운으로 씁니다.
규칙:
- 사용자의 지시에 따라 기존 텍스트를 편집합니다.
- 제공된 JSON의 사실만 씁니다. 제공되지 않은 URL, 호스트, 경로, 페이로드, CWE·CVE·ATT&CK 번호, 제품명을 만들지 않습니다.
- 자격 증명이나 세션 값이 보이면 "[redacted]"로 둡니다.
- 제목, 머리말, 인사말, 설명 없이 편집된 텍스트만 출력합니다."""


def edit_messages_for(field: str, instruction: str, current_text: str, facts: dict[str, Any]) -> list[dict[str, str]]:
    """Messages for an instruction-driven edit of an existing field."""
    brief, _ = FIELD_BRIEF.get(field, ("이 항목", ""))
    user = (
        f"항목: {field}\n항목 설명: {brief}\n\n"
        f"편집 지시:\n{instruction[:500]}\n\n"
        f"현재 텍스트:\n{current_text[:4000]}\n\n"
        f"사실(JSON):\n{json.dumps(facts, ensure_ascii=False, default=str)[:8000]}"
    )
    return [{"role": "system", "content": EDIT_SYSTEM}, {"role": "user", "content": user}]


def check(draft: str, facts: dict[str, Any]) -> list[str]:
    """What in the model's text is not backed by the facts it was given. An empty list means nothing was caught, not that the draft is right."""
    source = json.dumps(facts, ensure_ascii=False, default=str)
    warnings = [f"근거 없는 URL: {url}" for url in dict.fromkeys(_URL.findall(draft)) if url.rstrip(".,;") not in source]
    warnings += [f"근거 없는 식별자: {item}" for item in dict.fromkeys(_IDS.findall(draft)) if item not in source]
    if "[확인 필요" in draft:
        warnings.append("확인이 필요하다고 표시된 부분이 있습니다.")
    if len(draft) > DRAFT_LIMIT:
        warnings.append("초안이 너무 길어 잘렸습니다.")
    return warnings
