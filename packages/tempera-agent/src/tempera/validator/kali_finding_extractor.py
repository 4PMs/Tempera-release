"""kali_tool stdout에서 스캐너가 보고한 취약점 후보를 EvidenceFinding으로 추출한다.

이 모듈이 다루는 입력(stdout)은 공격자 제어 가능한 UNTRUSTED 데이터다. 따라서:
- 도구가 생성하는 구조화된 출력 형식(nuclei의 `[severity]` 태그, sqlmap의
  injectable 신호)만 보수적으로 매칭한다.
- 매칭 문자열 길이와 finding 개수를 모두 제한해, 조작된 출력으로 finding을
  대량 생성하지 못하게 한다.
- 생성된 finding은 모두 "스캐너 보고 후보"이며, 기존 검증(verification)
  라이프사이클을 그대로 거친다 — 이 모듈이 exploit 성공/취약 여부를 단정하지
  않는다.

이 모듈은 아무 것도 실행하지 않는다. 이미 저장된 실행 출력만 읽어 구조화한다.
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from tempera.validator.finding_validator import EvidenceFinding

# 한 번의 스캔 출력에서 만들 수 있는 finding 최대 개수(조작된 출력 방어).
_MAX_FINDINGS_PER_SCAN = 10
# finding 제목/요약에 포함하는 UNTRUSTED 발췌의 최대 길이.
_MAX_SNIPPET_CHARS = 200
# finding_type slug의 최대 길이.
_MAX_SLUG_CHARS = 48

_ALLOWED_NUCLEI_SEVERITIES = ("critical", "high", "medium", "low")

# nuclei 기본 출력 한 줄: "[template-id] [protocol] [severity] matched-url [extra]"
# 대괄호 토큰 3개(최소)와 그 뒤 matched-at를 잡는다. severity는 아래에서 검증한다.
_NUCLEI_LINE_RE = re.compile(
    r"\[(?P<template>[^\]]{1,120})\]\s*"
    r"\[(?P<proto>[^\]]{1,32})\]\s*"
    r"\[(?P<severity>critical|high|medium|low|info|unknown)\]"
    r"(?P<rest>[^\r\n]*)",
    re.IGNORECASE,
)

# sqlmap이 주입 가능 판정을 내릴 때 내보내는 신호들(보수적으로 선택).
_SQLMAP_INJECTABLE_RE = re.compile(
    r"(is vulnerable|appears to be injectable|is injectable|"
    r"sqlmap identified the following injection point)",
    re.IGNORECASE,
)
# sqlmap이 보고하는 파라미터 이름: "Parameter: id (GET)" 형태.
_SQLMAP_PARAM_RE = re.compile(r"Parameter:\s*(?P<param>[^\r\n(]{1,64})")

# UNTRUSTED 래퍼 태그(kali_tool_executor._wrap_untrusted). 내용만 파싱한다.
_UNTRUSTED_OPEN = "<UNTRUSTED_TOOL_OUTPUT>"
_UNTRUSTED_CLOSE = "</UNTRUSTED_TOOL_OUTPUT>"


def _unwrap(text: str) -> str:
    """UNTRUSTED 래퍼 태그가 있으면 제거하고 내용만 돌려준다."""
    if not text:
        return ""
    stripped = text.strip()
    if stripped.startswith(_UNTRUSTED_OPEN):
        stripped = stripped[len(_UNTRUSTED_OPEN):]
    end = stripped.find(_UNTRUSTED_CLOSE)
    if end != -1:
        stripped = stripped[:end]
    return stripped


def _slug(value: str) -> str:
    """finding_type 판별자용 slug(소문자, 영숫자/하이픈만, 길이 제한)."""
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug[:_MAX_SLUG_CHARS] or "item"


def _snippet(value: str) -> str:
    """UNTRUSTED 발췌를 한 줄로 정리하고 길이를 제한한다."""
    one_line = " ".join(value.split())
    if len(one_line) > _MAX_SNIPPET_CHARS:
        return one_line[:_MAX_SNIPPET_CHARS] + "…"
    return one_line


def _target_from_args(args: str) -> str:
    """tool_args에서 대상 URL/호스트를 best-effort로 추출한다."""
    match = re.search(r"https?://[^\s'\"]+", args or "")
    if match:
        return match.group(0)[:_MAX_SNIPPET_CHARS]
    # -u/--url/-t 다음 토큰, 또는 첫 비플래그 토큰.
    tokens = (args or "").split()
    for i, token in enumerate(tokens):
        if token in ("-u", "--url", "-t", "--target") and i + 1 < len(tokens):
            return tokens[i + 1][:_MAX_SNIPPET_CHARS]
    for token in tokens:
        if not token.startswith("-"):
            return token[:_MAX_SNIPPET_CHARS]
    return ""


def _first_url(text: str) -> str | None:
    match = re.search(r"https?://[^\s'\"]+", text or "")
    return match.group(0) if match else None


def build_findings_from_kali_output(
    *,
    tool: str,
    args: str,
    stdout: str,
    evidence_event_id: str | None,
    action_id: str | None,
    target_url: str | None = None,
) -> list[EvidenceFinding]:
    """kali_tool stdout에서 스캐너 보고 취약점 후보를 EvidenceFinding 목록으로 만든다.

    현재 nuclei와 sqlmap을 지원한다. 신호가 없으면 빈 리스트를 반환한다(정상).
    모든 finding은 scanner-reported 후보이며, finding_type에 판별자를 넣어
    같은 실행 이벤트에서 나온 서로 다른 취약점이 중복 제거로 유실되지 않게 한다.
    """
    content = _unwrap(stdout)
    if not content:
        return []

    tool_lower = (tool or "").lower()
    fallback_target = target_url or _target_from_args(args) or ""

    if tool_lower == "nuclei":
        return _build_nuclei_findings(
            content, evidence_event_id, action_id, fallback_target
        )
    if tool_lower == "sqlmap":
        return _build_sqlmap_findings(
            content, evidence_event_id, action_id, fallback_target
        )
    return []


def _build_nuclei_findings(
    content: str,
    evidence_event_id: str | None,
    action_id: str | None,
    fallback_target: str,
) -> list[EvidenceFinding]:
    findings: list[EvidenceFinding] = []
    seen_types: set[str] = set()
    for match in _NUCLEI_LINE_RE.finditer(content):
        severity = match.group("severity").lower()
        if severity not in _ALLOWED_NUCLEI_SEVERITIES:
            continue  # info/unknown은 finding으로 승격하지 않는다.
        template = match.group("template")
        rest = match.group("rest") or ""
        matched_url = _first_url(rest) or fallback_target
        finding_type = f"nuclei_{severity}_{_slug(template)}"
        if finding_type in seen_types:
            continue
        seen_types.add(finding_type)
        findings.append(
            EvidenceFinding(
                finding_type=finding_type,
                title=f"Nuclei scanner candidate [{severity}]: {_snippet(template)}",
                severity=severity,
                url=matched_url,
                evidence_event_id=evidence_event_id,
                action_id=action_id,
                status_code=None,
                content_type=None,
                surface_type=None,
                summary=(
                    f"nuclei가 '{_snippet(template)}' 템플릿으로 {severity} 심각도 후보를 "
                    f"보고했습니다 (matched: {_snippet(matched_url) or 'n/a'}). "
                    "스캐너 보고 후보이며 독립 검증이 필요합니다."
                ),
            )
        )
        if len(findings) >= _MAX_FINDINGS_PER_SCAN:
            break
    return findings


def _build_sqlmap_findings(
    content: str,
    evidence_event_id: str | None,
    action_id: str | None,
    fallback_target: str,
) -> list[EvidenceFinding]:
    if not _SQLMAP_INJECTABLE_RE.search(content):
        return []
    params = []
    for match in _SQLMAP_PARAM_RE.finditer(content):
        param = match.group("param").strip()
        if param and param not in params:
            params.append(param)
        if len(params) >= _MAX_FINDINGS_PER_SCAN:
            break
    param_label = ", ".join(_snippet(p) for p in params) if params else "확인된 파라미터"
    return [
        EvidenceFinding(
            finding_type="sqlmap_sqli",
            title="SQL injection candidate (sqlmap)",
            severity="high",
            url=fallback_target or (_first_url(content) or ""),
            evidence_event_id=evidence_event_id,
            action_id=action_id,
            status_code=None,
            content_type=None,
            surface_type=None,
            summary=(
                f"sqlmap이 SQL injection 주입 가능 지점을 보고했습니다 "
                f"(parameter: {param_label}). 스캐너 보고 후보이며 독립 검증이 필요합니다."
            ),
        )
    ]
