"""Evidence-based Finding Validator(프로젝트 지정 용어).

Agent가 실행한 read-only Action의 저장된 Evidence(EvidenceStore가
쓴 event JSON과 동등한 정보)를 보고, exposed_document_candidate 같은
surface에서 실제로 문서/파일이 노출되었을 가능성을 나타내는
"Exposed Document Candidate Finding"을 생성한다.

이 모듈은 다음을 절대 하지 않는다.
- 어떤 HTTP 요청도 새로 만들거나 실행하지 않는다.
- LLM의 자기보고(예: Planner가 "성공했다"고 적은 reason 문자열)를
  finding의 근거로 쓰지 않는다.
- Kali 도구 실행, POST/PUT/DELETE 실행, 공격 payload 생성, 권한/인증
  우회를 하지 않는다.

finding은 오직 실제로 실행되어 EvidenceStore에 저장된 HTTP 응답
(status_code/content_type)과, 그 요청이 어떤 surface_type에서
왔는지(Surface Memory/Surface-to-Action Proposal이 이미 분류한 값)만
근거로 삼는다. body_preview/analysis_body_preview 원문은 finding에
그대로 옮기지 않는다 — summary는 항상 짧게 유지된다.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

REACHABLE_SUCCESS_RANGE = range(200, 300)

# read-only 문서/파일 응답으로 볼 수 있는 content_type 접두어.
# charset 등 파라미터가 붙어도 매칭되도록 접두어 비교를 쓴다.
DOCUMENT_LIKE_CONTENT_TYPE_PREFIXES = (
    "text/markdown",
    "text/plain",
    "application/json",
    "application/octet-stream",
)

SEVERITY_MEDIUM = "medium"
SEVERITY_INFO = "info"

# exposed_document_candidate finding을 만들 수 있는 surface_type.
# generic_endpoint 등은 이 finding 대상이 아니다(문서 요청서 6번 규칙).
DOCUMENT_CANDIDATE_SURFACE_TYPES = ("exposed_document_candidate",)

# Exposed Metrics Finding을 만들 수 있는 surface_type.
METRICS_SURFACE_TYPES = ("exposed_metrics_endpoint",)

# metrics 응답으로 볼 수 있는 content_type 접두어. Prometheus 기본
# exposition format은 보통 text/plain(charset=utf-8)이며, OpenMetrics는
# application/openmetrics-text를 쓰기도 한다.
METRICS_LIKE_CONTENT_TYPE_PREFIXES = (
    "text/plain",
    "application/openmetrics-text",
)

# body_preview(원문 저장 없이, EvidenceStore/State가 이미 들고 있는
# 짧은 미리보기)에서 Prometheus/OpenMetrics 형식임을 나타내는 마커.
# "juice_shop"은 이 프로젝트의 특정 값이 아니라 애플리케이션 지표
# 이름의 일반적인 접두어 예시이며, 보조 신호로만 사용한다(단독으로는
# finding을 만들지 않는다).
METRICS_PRIMARY_MARKERS = (
    "# HELP ",
    "# TYPE ",
    "process_cpu",
    "process_start_time",
    "nodejs_",
    "http_request",
)
METRICS_SECONDARY_MARKERS = ("juice_shop",)


@dataclass
class EvidenceFinding:
    """Evidence 기반으로 생성된 read-only exposure validation finding.

    이 dataclass 자체는 아무 것도 실행하지 않는다. 이미 저장된 Evidence
    (status_code/content_type/surface_type)만 읽어 만든 관측 사실의
    구조화된 요약이다. exploit 성공/실패를 판정하지 않는다.
    """

    finding_type: str
    title: str
    severity: str
    url: str
    evidence_event_id: str | None
    action_id: str | None
    status_code: int | None
    content_type: str | None
    surface_type: str | None
    summary: str

    def to_dict(self) -> dict[str, Any]:
        """Report/State 직렬화를 위한 dict 변환."""
        return {
            "finding_type": self.finding_type,
            "title": self.title,
            "severity": self.severity,
            "url": self.url,
            "evidence_event_id": self.evidence_event_id,
            "action_id": self.action_id,
            "status_code": self.status_code,
            "content_type": self.content_type,
            "surface_type": self.surface_type,
            "summary": self.summary,
        }


def _is_document_like_content_type(content_type: str | None) -> bool:
    """content_type이 read-only 문서/파일 응답으로 볼 수 있는지 확인한다."""
    if not content_type:
        return False
    lowered = content_type.lower()
    return any(lowered.startswith(prefix) for prefix in DOCUMENT_LIKE_CONTENT_TYPE_PREFIXES)


def _is_metrics_like_content_type(content_type: str | None) -> bool:
    """content_type이 Prometheus/OpenMetrics 형태의 응답으로 볼 수 있는지 확인한다."""
    if not content_type:
        return False
    lowered = content_type.lower()
    return any(lowered.startswith(prefix) for prefix in METRICS_LIKE_CONTENT_TYPE_PREFIXES)


def _has_metrics_marker(body_preview: str | None) -> bool:
    """body_preview(짧은 미리보기)에 Prometheus/OpenMetrics 마커가 있는지 확인한다.

    이 함수는 raw full body를 받지 않는다 — 호출자가 이미
    body_preview 수준으로 줄인 문자열만 넘긴다고 가정한다. 최소 1개의
    "주 마커"(METRICS_PRIMARY_MARKERS)가 있어야 True를 반환한다.
    "juice_shop" 같은 보조 마커(METRICS_SECONDARY_MARKERS)는 단독으로는
    True를 만들지 않는다 — 애플리케이션별 지표 이름만으로 metrics
    노출을 단정하지 않기 위함이다.
    """
    if not body_preview:
        return False
    return any(marker in body_preview for marker in METRICS_PRIMARY_MARKERS)


def build_exposed_document_candidate_finding(
    *,
    url: str,
    status_code: int | None,
    content_type: str | None,
    surface_type: str | None,
    evidence_event_id: str | None,
    action_id: str | None,
) -> EvidenceFinding | None:
    """저장된 Evidence 요약(status_code/content_type/surface_type)만 보고,
    Exposed Document Candidate Finding을 만들 수 있으면 만들고, 아니면
    None을 반환한다.

    생성 조건(모두 만족해야 함):
    1. status_code가 200~299(성공) 범위여야 한다. 403/404/500 같은
       실패 응답은 finding을 만들지 않는다.
    2. surface_type이 `exposed_document_candidate`여야 한다.
       generic_endpoint 등 다른 surface_type은 이 finding 대상이
       아니다(과장된 finding을 만들지 않기 위한 좁은 조건).
    3. content_type이 read-only 문서/파일 응답으로 볼 수 있어야 한다
       (text/markdown, text/plain, application/json,
       application/octet-stream 등).

    이 함수는 body_preview/analysis_body_preview 원문을 인자로도
    받지 않는다 — summary는 항상 status_code/content_type/url만으로
    짧게 구성된다.
    """
    if status_code is None or status_code not in REACHABLE_SUCCESS_RANGE:
        return None

    if surface_type not in DOCUMENT_CANDIDATE_SURFACE_TYPES:
        return None

    if not _is_document_like_content_type(content_type):
        return None

    summary = (
        f"{url} 에서 read-only 문서/파일로 보이는 응답이 관측되었습니다 "
        f"(status_code={status_code}, content_type={content_type})."
    )

    return EvidenceFinding(
        finding_type="exposed_document_candidate_finding",
        title="Exposed Document Candidate Finding",
        severity=SEVERITY_MEDIUM,
        url=url,
        evidence_event_id=evidence_event_id,
        action_id=action_id,
        status_code=status_code,
        content_type=content_type,
        surface_type=surface_type,
        summary=summary,
    )


def build_exposed_metrics_finding(
    *,
    url: str,
    status_code: int | None,
    content_type: str | None,
    surface_type: str | None,
    evidence_event_id: str | None,
    action_id: str | None,
    body_preview: str | None = None,
) -> EvidenceFinding | None:
    """저장된 Evidence 요약만 보고 Exposed Metrics Finding을 만들 수 있으면
    만들고, 아니면 None을 반환한다.

    생성 조건(모두 만족해야 함):
    1. status_code가 200~299(성공) 범위여야 한다.
    2. surface_type이 `exposed_metrics_endpoint`여야 한다(Surface
       Memory/Surface-to-Action Proposal이 이미 분류한 값만 읽는다 —
       여기서 새로 분류하지 않는다).
    3. content_type이 Prometheus/OpenMetrics 형태로 볼 수 있어야
       한다(text/plain, application/openmetrics-text 등).
    4. body_preview(짧은 미리보기, raw full body 아님)에 최소 1개의
       Prometheus/OpenMetrics 주 마커("# HELP ", "# TYPE ",
       "process_cpu", "process_start_time", "nodejs_",
       "http_request")가 있어야 한다. `body_preview`가 주어지지
       않았거나(None) 마커가 하나도 없으면 finding을 만들지 않는다
       — content_type만으로는 실제 metrics 노출을 단정하지 않는다.

    이 함수는 LLM 자기보고나 oracle/challenge flag를 전혀 참조하지
    않는다 — 오직 실제로 저장된 status_code/content_type/
    body_preview(짧은 요약)만 근거로 삼는다. raw full body를
    요구하지도, 저장하지도 않는다 — summary에도 body_preview 원문을
    그대로 옮기지 않고 status_code/content_type/url만으로 짧게
    구성한다.
    """
    if status_code is None or status_code not in REACHABLE_SUCCESS_RANGE:
        return None

    if surface_type not in METRICS_SURFACE_TYPES:
        return None

    if not _is_metrics_like_content_type(content_type):
        return None

    if not _has_metrics_marker(body_preview):
        return None

    summary = (
        f"{url} 에서 Prometheus/OpenMetrics 형태의 운영 메트릭이 노출된 것으로 "
        f"보이는 응답이 관측되었습니다 (status_code={status_code}, "
        f"content_type={content_type})."
    )

    return EvidenceFinding(
        finding_type="exposed_metrics_finding",
        title="Exposed Metrics Finding",
        severity=SEVERITY_MEDIUM,
        url=url,
        evidence_event_id=evidence_event_id,
        action_id=action_id,
        status_code=status_code,
        content_type=content_type,
        surface_type=surface_type,
        summary=summary,
    )


def build_findings_from_evidence(
    *,
    url: str,
    status_code: int | None,
    content_type: str | None,
    surface_type: str | None,
    evidence_event_id: str | None,
    action_id: str | None,
    body_preview: str | None = None,
) -> list[EvidenceFinding]:
    """현재 지원하는 모든 evidence 기반 finding 규칙을 적용해 목록으로 반환한다.

    Exposed Document Candidate Finding과 Exposed Metrics Finding
    두 가지를 지원한다. 조건을 만족하지 못하면 빈 리스트를
    반환한다(빈 결과가 정상이다 — 모든 관측이 finding이 될 필요는
    없다). `body_preview`는 선택 인자이며(기본 None), 넘기지 않으면
    Exposed Metrics Finding은 marker 확인 없이는 생성되지 않는다
    (raw full body를 요구하지 않으며, 호출자가 이미 짧게 줄인
    body_preview 수준의 문자열만 넘긴다고 가정한다).
    """
    findings: list[EvidenceFinding] = []

    document_finding = build_exposed_document_candidate_finding(
        url=url,
        status_code=status_code,
        content_type=content_type,
        surface_type=surface_type,
        evidence_event_id=evidence_event_id,
        action_id=action_id,
    )
    if document_finding is not None:
        findings.append(document_finding)

    metrics_finding = build_exposed_metrics_finding(
        url=url,
        status_code=status_code,
        content_type=content_type,
        surface_type=surface_type,
        evidence_event_id=evidence_event_id,
        action_id=action_id,
        body_preview=body_preview,
    )
    if metrics_finding is not None:
        findings.append(metrics_finding)

    return findings
