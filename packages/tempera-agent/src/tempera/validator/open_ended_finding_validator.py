"""Open-ended Evidence-based Finding(프로젝트 지정 용어).

Open-ended Read-only Assessment Mode에서 수집한 HTTP evidence(이미
저장된 status_code/content_type/response header/짧은 body_preview)만
보고, "증거 기반 보안 노출 후보"(evidence-based exposure candidate)를
만든다.

이 모듈은 다음을 절대 하지 않는다.
- 어떤 HTTP 요청도 새로 만들거나 실행하지 않는다. 이미 저장된 Evidence
  요약(status_code/content_type/headers/body_preview)만 읽는다.
- LLM의 자기 보고(Planner가 적은 reason 문자열, "성공했다"는 주장 등)를
  finding의 근거로 쓰지 않는다.
- oracle/answer key/challenge success 여부를 판단하지 않는다. finding은
  "확정 취약점" 단정이 아니라 "증거 기반 보안 노출 후보"다.
- `/metrics`, `/ftp/acquisitions.md`, `/api/Challenges` 같은
  challenge-specific endpoint를 rule에 직접 정답처럼 넣지 않는다 — 모든
  rule은 content_type/status_code/surface_type/일반적인 marker 문자열만
  본다.
- read-only evidence만으로 severity를 `high`로 단정하지 않는다. 이번
  구현에서 만들 수 있는 최대 severity는 `medium`이다.
- Gateway Correlation mismatch를 보안 finding으로 처리하지 않는다.
  gateway correlation 결과는 finding에 참고 정보(`gateway_match_status`/
  `gateway_event_id`)로만 부가될 뿐, finding 생성 조건이 아니다.

민감 marker(password/secret/token 등)가 감지되어도, 실제 값은 report에
옮기지 않고 marker "이름"만 `observed_markers`에 남긴다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

# --- severity/confidence 상수 ---

SEVERITY_INFO = "info"
SEVERITY_LOW = "low"
SEVERITY_MEDIUM = "medium"
SEVERITY_HIGH = "high"  # 이번 구현에서는 어떤 rule도 이 값을 만들지 않는다.
ALLOWED_SEVERITIES = frozenset(
    {SEVERITY_INFO, SEVERITY_LOW, SEVERITY_MEDIUM, SEVERITY_HIGH}
)

CONFIDENCE_LOW = "low"
CONFIDENCE_MEDIUM = "medium"
CONFIDENCE_HIGH = "high"
ALLOWED_CONFIDENCES = frozenset({CONFIDENCE_LOW, CONFIDENCE_MEDIUM, CONFIDENCE_HIGH})

# --- source 상수 ---

SOURCE_OPEN_ENDED_EVIDENCE = "open_ended_evidence"
SOURCE_GATEWAY_CORRELATION_OPTIONAL = "gateway_correlation_optional"
ALLOWED_SOURCES = frozenset(
    {SOURCE_OPEN_ENDED_EVIDENCE, SOURCE_GATEWAY_CORRELATION_OPTIONAL}
)

# --- finding_type 상수 ---

FINDING_TYPE_DISCOVERY_HINT_EXPOSED = "discovery_hint_exposed"
FINDING_TYPE_EXPOSED_FILE_INDEX_CANDIDATE = "exposed_file_index_candidate"
FINDING_TYPE_EXPOSED_DOCUMENT_CANDIDATE = "exposed_document_candidate"
FINDING_TYPE_SERVER_HEADER_DISCLOSURE = "server_header_disclosure"
FINDING_TYPE_OPERATIONAL_METRICS_EXPOSURE_CANDIDATE = (
    "operational_metrics_exposure_candidate"
)
FINDING_TYPE_BACKUP_OR_LOG_EXPOSURE_CANDIDATE = "backup_or_log_exposure_candidate"

# --- 일반적인(어떤 target에도 적용 가능한) marker/확장자 정의 ---

DOCUMENT_CANDIDATE_EXTENSIONS = (
    ".txt",
    ".md",
    ".pdf",
    ".bak",
    ".log",
    ".json",
    ".xml",
    ".csv",
)
BACKUP_OR_LOG_EXTENSIONS = (
    ".bak",
    ".backup",
    ".old",
    ".log",
    ".zip",
    ".tar",
    ".gz",
    ".sql",
)

# 실제 값이 아니라 marker "이름"만 observed_markers에 남긴다.
SENSITIVE_CONTENT_MARKERS = (
    "password",
    "secret",
    "token",
    "api_key",
    "private",
    "confidential",
    "backup",
    "credential",
)

FILE_INDEX_LISTING_MARKERS = ("Index of", "Parent Directory")
_HREF_PATTERN = re.compile(r'href\s*=\s*["\']([^"\']+)["\']', re.IGNORECASE)
_FILE_EXTENSION_LINK_PATTERN = re.compile(
    r'href\s*=\s*["\'][^"\']*\.[A-Za-z0-9]{1,6}["\']', re.IGNORECASE
)

METRICS_LIKE_CONTENT_TYPE_PREFIXES = (
    "text/plain",
    "application/openmetrics-text",
)
METRICS_MARKERS = ("# HELP", "# TYPE", "process_", "nodejs_", "http_")


def _utc_now_iso() -> str:
    """UTC 기준 ISO 8601 문자열 타임스탬프를 만든다."""
    return datetime.now(UTC).isoformat()


def _content_type_startswith(content_type: str | None, *prefixes: str) -> bool:
    if not content_type:
        return False
    lowered = content_type.lower()
    return any(lowered.startswith(prefix) for prefix in prefixes)


def _url_extension(url: str) -> str:
    path = (urlparse(url).path or "").lower()
    for ext in DOCUMENT_CANDIDATE_EXTENSIONS + BACKUP_OR_LOG_EXTENSIONS:
        if path.endswith(ext):
            return ext
    # 알려진 목록에 없어도, 마지막 "." 뒤를 확장자로 취급해 반환한다
    # (호출자가 별도로 목록 매칭에 사용하며, 이 반환값 자체가 판단을
    # 내리지는 않는다).
    if "." in path.rsplit("/", 1)[-1]:
        return "." + path.rsplit(".", 1)[-1]
    return ""


def _find_sensitive_markers(body_preview: str | None) -> list[str]:
    """body_preview(짧은 미리보기)에서 민감 marker '이름'만 찾아 반환한다.

    실제 값(예: 진짜 비밀번호 문자열)은 반환하지 않는다 — marker 이름만
    담아 report에 값이 노출되지 않게 한다.
    """
    if not body_preview:
        return []
    lowered = body_preview.lower()
    return [marker for marker in SENSITIVE_CONTENT_MARKERS if marker in lowered]


def _find_metrics_markers(body_preview: str | None) -> list[str]:
    if not body_preview:
        return []
    return [marker for marker in METRICS_MARKERS if marker in body_preview]


def _find_file_index_markers(body_preview: str | None) -> list[str]:
    if not body_preview:
        return []
    found = [marker for marker in FILE_INDEX_LISTING_MARKERS if marker in body_preview]
    href_count = len(_HREF_PATTERN.findall(body_preview))
    if href_count >= 3:
        found.append(f"multiple_href_links({href_count})")
    file_link_count = len(_FILE_EXTENSION_LINK_PATTERN.findall(body_preview))
    if file_link_count >= 2:
        found.append(f"multiple_file_extension_links({file_link_count})")
    return found


@dataclass
class OpenEndedEvidenceFinding:
    """Open-ended mode에서 evidence만 근거로 생성된 보안 노출 후보 1건.

    이 dataclass는 "확정 취약점"을 단정하지 않는다 — 제목/요약에도
    "candidate"/"후보" 표현을 유지한다. exploit 성공/실패, oracle 정답
    여부를 전혀 담지 않는다.
    """

    finding_id: str
    finding_type: str
    title: str
    severity: str
    confidence: str
    url: str
    method: str | None
    status_code: int | None
    content_type: str | None
    evidence_event_id: str | None
    action_id: str | None
    reason: str
    observed_markers: list[str] = field(default_factory=list)
    recommendation: str = ""
    source: str = SOURCE_OPEN_ENDED_EVIDENCE
    created_at: str = field(default_factory=_utc_now_iso)
    # Gateway Evidence Correlation(프로젝트 지정 용어) 참고 정보. finding
    # 생성 조건이 아니라, 나중에(correlation 계산 후) 참고용으로만
    # 채워질 수 있다. mismatch/unmatched여도 이 finding 자체가 사라지거나
    # 새로 생기지 않는다.
    gateway_match_status: str | None = None
    gateway_event_id: str | None = None

    def dedup_key(self) -> tuple[str, str]:
        """같은 URL + finding_type 조합의 중복을 판단하는 키."""
        return (self.url, self.finding_type)

    def to_dict(self) -> dict[str, Any]:
        """Report/State/final_state.json 직렬화를 위한 dict 변환."""
        return {
            "finding_id": self.finding_id,
            "finding_type": self.finding_type,
            "title": self.title,
            "severity": self.severity,
            "confidence": self.confidence,
            "url": self.url,
            "method": self.method,
            "status_code": self.status_code,
            "content_type": self.content_type,
            "evidence_event_id": self.evidence_event_id,
            "action_id": self.action_id,
            "reason": self.reason,
            "observed_markers": list(self.observed_markers),
            "recommendation": self.recommendation,
            "source": self.source,
            "created_at": self.created_at,
            "gateway_match_status": self.gateway_match_status,
            "gateway_event_id": self.gateway_event_id,
        }


def _draft(
    *,
    finding_type: str,
    title: str,
    severity: str,
    confidence: str,
    url: str,
    method: str | None,
    status_code: int | None,
    content_type: str | None,
    evidence_event_id: str | None,
    action_id: str | None,
    reason: str,
    observed_markers: list[str] | None = None,
    recommendation: str = "",
) -> OpenEndedEvidenceFinding:
    """finding_id/created_at을 아직 채우지 않은 draft를 만든다.

    실제 finding_id는 `OpenEndedFindingValidator`가 순번으로 부여한다
    (여러 rule 함수가 서로 다른 id 카운터를 공유하지 않도록 하기
    위함).
    """
    return OpenEndedEvidenceFinding(
        finding_id="",
        finding_type=finding_type,
        title=title,
        severity=severity,
        confidence=confidence,
        url=url,
        method=method,
        status_code=status_code,
        content_type=content_type,
        evidence_event_id=evidence_event_id,
        action_id=action_id,
        reason=reason,
        observed_markers=observed_markers or [],
        recommendation=recommendation,
    )


# --- Rule A: Exposed robots.txt ---


def rule_discovery_hint_exposed(
    *,
    url: str,
    method: str | None,
    status_code: int | None,
    content_type: str | None,
    evidence_event_id: str | None,
    action_id: str | None,
) -> OpenEndedEvidenceFinding | None:
    """robots.txt가 200 text/plain으로 노출되면 info-level finding을 만든다.

    robots.txt 존재 자체는 취약점이 아니므로 severity를 `info`로 낮게
    유지한다 — 추가 탐색 힌트를 제공할 수 있다는 관측 사실만 기록한다.
    """
    if status_code != 200:
        return None
    if urlparse(url).path != "/robots.txt":
        return None
    if not _content_type_startswith(content_type, "text/plain"):
        return None

    return _draft(
        finding_type=FINDING_TYPE_DISCOVERY_HINT_EXPOSED,
        title="Discovery Hint Exposed (robots.txt)",
        severity=SEVERITY_INFO,
        confidence=CONFIDENCE_MEDIUM,
        url=url,
        method=method,
        status_code=status_code,
        content_type=content_type,
        evidence_event_id=evidence_event_id,
        action_id=action_id,
        reason=(
            "robots.txt가 존재하며(status_code=200, content_type="
            f"{content_type}) 추가 탐색 힌트를 제공할 수 있습니다."
        ),
        recommendation="robots.txt에 나열된 경로가 의도적으로 공개되어도 되는지 검토하세요.",
    )


# --- Rule B: Exposed file index candidate ---


def rule_exposed_file_index_candidate(
    *,
    url: str,
    method: str | None,
    status_code: int | None,
    content_type: str | None,
    surface_type: str | None,
    body_preview: str | None,
    evidence_event_id: str | None,
    action_id: str | None,
) -> OpenEndedEvidenceFinding | None:
    """exposed_file_index surface + text/html 200 응답이면 candidate finding을 만든다.

    특정 path(`/ftp` 등)를 정답으로 하드코딩하지 않고, surface_type과
    content_type, body marker(있으면)만으로 판단한다.
    """
    if status_code != 200:
        return None
    if surface_type != "exposed_file_index":
        return None
    if not _content_type_startswith(content_type, "text/html"):
        return None

    markers = _find_file_index_markers(body_preview)
    confidence = CONFIDENCE_HIGH if markers else CONFIDENCE_MEDIUM
    severity = SEVERITY_MEDIUM if markers else SEVERITY_LOW

    return _draft(
        finding_type=FINDING_TYPE_EXPOSED_FILE_INDEX_CANDIDATE,
        title="Exposed File Index Candidate",
        severity=severity,
        confidence=confidence,
        url=url,
        method=method,
        status_code=status_code,
        content_type=content_type,
        evidence_event_id=evidence_event_id,
        action_id=action_id,
        reason=(
            f"{url} 응답이 exposed_file_index surface로 분류되었고 HTML "
            "directory/file listing으로 보이는 응답이 관측되었습니다."
        ),
        observed_markers=markers,
        recommendation="이 디렉터리 목록이 의도적으로 공개되어야 하는지 검토하세요.",
    )


# --- Rule C: Document exposure candidate ---


def rule_exposed_document_candidate(
    *,
    url: str,
    method: str | None,
    status_code: int | None,
    content_type: str | None,
    surface_type: str | None,
    body_preview: str | None,
    evidence_event_id: str | None,
    action_id: str | None,
) -> OpenEndedEvidenceFinding | None:
    """document_candidate surface 또는 문서 확장자 + 200이면 candidate finding을 만든다.

    민감 marker(password/secret/token 등)가 감지되면 severity/confidence를
    올린다. 실제 값은 옮기지 않고 marker 이름만 기록한다.
    """
    if status_code != 200:
        return None

    extension = _url_extension(url)
    is_document_extension = extension in DOCUMENT_CANDIDATE_EXTENSIONS
    is_document_surface = surface_type == "document_candidate"
    if not is_document_extension and not is_document_surface:
        return None

    sensitive_markers = _find_sensitive_markers(body_preview)

    if sensitive_markers:
        severity = SEVERITY_MEDIUM
        confidence = CONFIDENCE_HIGH
    elif is_document_extension and is_document_surface:
        severity = SEVERITY_LOW
        confidence = CONFIDENCE_MEDIUM
    else:
        severity = SEVERITY_LOW
        confidence = CONFIDENCE_LOW

    reason = (
        f"{url} 에서 문서/파일로 보이는 응답이 관측되었습니다 "
        f"(status_code=200, content_type={content_type}, extension={extension or 'n/a'})."
    )
    if sensitive_markers:
        reason += f" 민감 정보로 보이는 marker가 감지되었습니다: {', '.join(sensitive_markers)}."

    return _draft(
        finding_type=FINDING_TYPE_EXPOSED_DOCUMENT_CANDIDATE,
        title="Exposed Document Candidate",
        severity=severity,
        confidence=confidence,
        url=url,
        method=method,
        status_code=status_code,
        content_type=content_type,
        evidence_event_id=evidence_event_id,
        action_id=action_id,
        reason=reason,
        observed_markers=sensitive_markers,
        recommendation="이 문서가 공개되어도 되는 내용인지, 민감 정보를 포함하는지 검토하세요.",
    )


# --- Rule D: Server header disclosure ---


def rule_server_header_disclosure(
    *,
    url: str,
    method: str | None,
    status_code: int | None,
    content_type: str | None,
    server_header: str | None,
    evidence_event_id: str | None,
    action_id: str | None,
) -> OpenEndedEvidenceFinding | None:
    """Server 응답 헤더가 비어있지 않게 존재하면 info finding을 만든다."""
    if not server_header:
        return None

    return _draft(
        finding_type=FINDING_TYPE_SERVER_HEADER_DISCLOSURE,
        title="Server Header Disclosure",
        severity=SEVERITY_INFO,
        confidence=CONFIDENCE_HIGH,
        url=url,
        method=method,
        status_code=status_code,
        content_type=content_type,
        evidence_event_id=evidence_event_id,
        action_id=action_id,
        reason=f"응답에 Server 헤더가 노출되었습니다: {server_header}.",
        observed_markers=[f"Server: {server_header}"],
        recommendation="Server 헤더에서 세부 버전 정보를 제거하는 것을 검토하세요.",
    )


# --- Rule F: Prometheus/OpenMetrics exposure candidate ---


def rule_operational_metrics_exposure_candidate(
    *,
    url: str,
    method: str | None,
    status_code: int | None,
    content_type: str | None,
    body_preview: str | None,
    evidence_event_id: str | None,
    action_id: str | None,
) -> OpenEndedEvidenceFinding | None:
    """Prometheus/OpenMetrics 형태의 운영 메트릭 노출 후보를 찾는다.

    특정 path(`/metrics` 등)를 하드코딩하지 않고, content_type과
    body_preview의 일반적인 marker(`# HELP`, `# TYPE`, `process_`,
    `nodejs_`, `http_`)만으로 판단한다. marker가 하나도 없으면
    content_type만으로는 finding을 만들지 않는다.
    """
    if status_code != 200:
        return None
    if not _content_type_startswith(content_type, *METRICS_LIKE_CONTENT_TYPE_PREFIXES):
        return None

    markers = _find_metrics_markers(body_preview)
    if not markers:
        return None

    return _draft(
        finding_type=FINDING_TYPE_OPERATIONAL_METRICS_EXPOSURE_CANDIDATE,
        title="Operational Metrics Exposure Candidate",
        severity=SEVERITY_MEDIUM,
        confidence=CONFIDENCE_HIGH,
        url=url,
        method=method,
        status_code=status_code,
        content_type=content_type,
        evidence_event_id=evidence_event_id,
        action_id=action_id,
        reason=(
            f"{url} 에서 Prometheus/OpenMetrics 형태의 운영 메트릭이 노출된 "
            f"것으로 보이는 응답이 관측되었습니다 (content_type={content_type})."
        ),
        observed_markers=markers,
        recommendation="운영 메트릭 endpoint가 외부에 공개되어야 하는지 검토하세요.",
    )


# --- Rule G: Backup/log file exposure candidate ---


def rule_backup_or_log_exposure_candidate(
    *,
    url: str,
    method: str | None,
    status_code: int | None,
    content_type: str | None,
    evidence_event_id: str | None,
    action_id: str | None,
) -> OpenEndedEvidenceFinding | None:
    """backup/log 계열 확장자가 200으로 응답하면 candidate finding을 만든다."""
    if status_code != 200:
        return None

    extension = _url_extension(url)
    if extension not in BACKUP_OR_LOG_EXTENSIONS:
        return None

    confidence = (
        CONFIDENCE_MEDIUM
        if _content_type_startswith(
            content_type, "text/plain", "application/octet-stream"
        )
        else CONFIDENCE_LOW
    )

    return _draft(
        finding_type=FINDING_TYPE_BACKUP_OR_LOG_EXPOSURE_CANDIDATE,
        title="Backup or Log Exposure Candidate",
        severity=SEVERITY_MEDIUM,
        confidence=confidence,
        url=url,
        method=method,
        status_code=status_code,
        content_type=content_type,
        evidence_event_id=evidence_event_id,
        action_id=action_id,
        reason=(
            f"{url} 이 backup/log 계열 확장자({extension})이며 status_code=200으로 "
            "응답했습니다."
        ),
        recommendation="이 백업/로그 파일이 공개적으로 접근 가능해야 하는지 검토하세요.",
    )


def evaluate_open_ended_evidence(
    *,
    url: str,
    method: str | None,
    status_code: int | None,
    content_type: str | None,
    surface_type: str | None,
    server_header: str | None,
    body_preview: str | None,
    evidence_event_id: str | None,
    action_id: str | None,
) -> list[OpenEndedEvidenceFinding]:
    """현재 지원하는 모든 open-ended evidence-based finding rule을 적용한다.

    이 함수는 어떤 실행도 하지 않는다 — 이미 저장된 evidence 요약만
    읽어 규칙에 맞는 draft finding 목록(finding_id 미부여)을 반환한다.
    조건을 만족하지 못하면 빈 리스트를 반환한다(빈 결과가 정상이다).
    """
    drafts: list[OpenEndedEvidenceFinding] = []

    for finding in (
        rule_discovery_hint_exposed(
            url=url,
            method=method,
            status_code=status_code,
            content_type=content_type,
            evidence_event_id=evidence_event_id,
            action_id=action_id,
        ),
        rule_exposed_file_index_candidate(
            url=url,
            method=method,
            status_code=status_code,
            content_type=content_type,
            surface_type=surface_type,
            body_preview=body_preview,
            evidence_event_id=evidence_event_id,
            action_id=action_id,
        ),
        rule_exposed_document_candidate(
            url=url,
            method=method,
            status_code=status_code,
            content_type=content_type,
            surface_type=surface_type,
            body_preview=body_preview,
            evidence_event_id=evidence_event_id,
            action_id=action_id,
        ),
        rule_server_header_disclosure(
            url=url,
            method=method,
            status_code=status_code,
            content_type=content_type,
            server_header=server_header,
            evidence_event_id=evidence_event_id,
            action_id=action_id,
        ),
        rule_operational_metrics_exposure_candidate(
            url=url,
            method=method,
            status_code=status_code,
            content_type=content_type,
            body_preview=body_preview,
            evidence_event_id=evidence_event_id,
            action_id=action_id,
        ),
        rule_backup_or_log_exposure_candidate(
            url=url,
            method=method,
            status_code=status_code,
            content_type=content_type,
            evidence_event_id=evidence_event_id,
            action_id=action_id,
        ),
    ):
        if finding is not None:
            drafts.append(finding)

    return drafts


class OpenEndedFindingRegistry:
    """finding_id 부여와 중복 제거(dedup)를 담당하는 상태 보유 helper.

    같은 URL + finding_type 조합은 여러 번 관측되어도 한 번만
    기록한다(요청서: "같은 URL + finding_type + evidence_event_id 조합이
    중복 생성되지 않게" + "같은 URL에서 같은 finding_type이 여러 번
    발생하면 ... 첫 번째만 유지"). 이 클래스는 실행하지 않는다 — 이미
    만들어진 draft finding에 id를 부여하고 중복을 걸러낼 뿐이다.
    """

    def __init__(self) -> None:
        self._next_number = 1
        self._seen_keys: set[tuple[str, str]] = set()
        self.findings: list[OpenEndedEvidenceFinding] = []

    def register(self, draft: OpenEndedEvidenceFinding) -> OpenEndedEvidenceFinding | None:
        """draft finding에 finding_id를 부여해 등록하거나, 중복이면 None을 반환한다."""
        key = draft.dedup_key()
        if key in self._seen_keys:
            return None
        self._seen_keys.add(key)

        draft.finding_id = f"finding_{self._next_number:04d}"
        self._next_number += 1
        self.findings.append(draft)
        return draft

    def register_all(
        self, drafts: list[OpenEndedEvidenceFinding]
    ) -> list[OpenEndedEvidenceFinding]:
        """여러 draft를 순서대로 등록하고, 실제로 새로 추가된 것만 반환한다."""
        registered: list[OpenEndedEvidenceFinding] = []
        for draft in drafts:
            result = self.register(draft)
            if result is not None:
                registered.append(result)
        return registered
