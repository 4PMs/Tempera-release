"""Surface Memory(프로젝트 지정 용어): 관측된 HTTP 응답을 공격표면 후보로
구조화해 기억하는 모듈.

Surface Memory는 실제 공격을 수행하지 않는다. Restraint Engine(프로젝트
지정 용어)을 통과해 실행된 read-only 관찰 결과만을 바탕으로, 다음 단계의
Planner(LLMPlanner/Tool Planner 등)가 어떤 표면부터 확인할지 판단할 때
참고할 수 있는 분류된 요약만 만든다. 새 요청을 만들거나 판단을 대신하지
않는다.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

DISCOVERY_HINT_PATHS = ("/robots.txt", "/sitemap.xml", "/.well-known/security.txt")
REACHABLE_STATUS_RANGE = range(200, 400)
DOCUMENT_CANDIDATE_EXTENSIONS = (
    ".md",
    ".pdf",
    ".txt",
    ".bak",
    ".json",
    ".yml",
    ".yaml",
    ".zip",
)
EXPOSED_FILE_INDEX_PATH_PREFIXES = (
    "/files",
    "/public",
    "/downloads",
    "/backup",
    "/backups",
    "/docs",
    "/documents",
)
AUTH_REQUIREMENTS = frozenset({"unknown", "required", "not_required"})
PARAMETER_LOCATIONS = frozenset({"query", "form", "body", "path", "header"})
ENDPOINT_METHODS = frozenset(
    {"GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE"}
)


def _matches_path_prefix(path: str, prefixes: tuple[str, ...]) -> bool:
    return any(path == prefix or path.startswith(f"{prefix}/") for prefix in prefixes)


@dataclass
class EndpointParameter:
    """발견된 endpoint가 받는 parameter의 값 없는 구조 요약."""

    name: str
    location: str
    input_type: str | None = None
    required: bool | None = None
    hidden: bool = False
    value_present: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name:
            raise ValueError("endpoint parameter name은 비어 있으면 안 됩니다.")
        if self.location not in PARAMETER_LOCATIONS:
            raise ValueError(
                "endpoint parameter location은 query/form/body/path/header 중 하나여야 합니다."
            )
        if self.input_type is not None and not isinstance(self.input_type, str):
            raise TypeError("endpoint parameter input_type은 문자열 또는 None이어야 합니다.")
        if self.required is not None and not isinstance(self.required, bool):
            raise TypeError("endpoint parameter required는 bool 또는 None이어야 합니다.")
        if not isinstance(self.hidden, bool):
            raise TypeError("endpoint parameter hidden은 bool이어야 합니다.")
        if not isinstance(self.value_present, bool):
            raise TypeError("endpoint parameter value_present는 bool이어야 합니다.")

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "location": self.location,
            "input_type": self.input_type,
            "required": self.required,
            "hidden": self.hidden,
            "value_present": self.value_present,
        }


@dataclass
class EndpointMetadata:
    """URL 중심 SurfaceCandidate에 연결되는 endpoint 계약 요약."""

    method: str
    discovery_source: str
    content_type: str | None = None
    parameters: list[EndpointParameter] = field(default_factory=list)
    auth_requirement: str = "unknown"

    def __post_init__(self) -> None:
        if not isinstance(self.method, str):
            raise TypeError("endpoint method는 문자열이어야 합니다.")
        self.method = self.method.upper()
        if self.method not in ENDPOINT_METHODS:
            raise ValueError("지원하지 않는 endpoint method입니다.")
        if not isinstance(self.discovery_source, str) or not self.discovery_source:
            raise ValueError("endpoint discovery_source는 비어 있으면 안 됩니다.")
        if self.content_type is not None and not isinstance(self.content_type, str):
            raise TypeError("endpoint content_type은 문자열 또는 None이어야 합니다.")
        if not isinstance(self.parameters, list) or not all(
            isinstance(parameter, EndpointParameter) for parameter in self.parameters
        ):
            raise TypeError("endpoint parameters는 EndpointParameter 목록이어야 합니다.")
        if not isinstance(self.auth_requirement, str) or (
            self.auth_requirement not in AUTH_REQUIREMENTS
        ):
            raise ValueError(
                "auth_requirement는 unknown/required/not_required 중 하나여야 합니다."
            )
    def to_dict(self, *, evidence_event_id: str | None = None) -> dict[str, Any]:
        return {
            "method": self.method,
            "content_type": self.content_type,
            "parameters": [parameter.to_dict() for parameter in self.parameters],
            "auth_requirement": self.auth_requirement,
            "discovery_source": self.discovery_source,
            "evidence_event_id": evidence_event_id,
        }


@dataclass
class SurfaceCandidate:
    """관측된 endpoint를 공격표면 후보로 구조화한 기록.

    attack_potential은 "low" / "medium" / "high" 중 하나이며, 이번 단계는
    read-only 관찰만 다루므로 "high"는 거의 사용하지 않는다.
    """

    url: str
    path: str
    surface_type: str
    attack_potential: str
    reason: str
    safe_next_actions: list[str] = field(default_factory=list)
    allowed_tools: list[str] = field(default_factory=list)
    requires_human_approval: bool = False
    evidence_event_id: str | None = None
    endpoint: EndpointMetadata | None = None

    def __post_init__(self) -> None:
        if self.endpoint is not None and not isinstance(self.endpoint, EndpointMetadata):
            raise TypeError("endpoint는 EndpointMetadata 또는 None이어야 합니다.")

    def to_dict(self) -> dict[str, Any]:
        """Report/State 직렬화에 쓰이는 dict로 변환한다."""
        return {
            "url": self.url,
            "path": self.path,
            "surface_type": self.surface_type,
            "attack_potential": self.attack_potential,
            "reason": self.reason,
            "safe_next_actions": list(self.safe_next_actions),
            "allowed_tools": list(self.allowed_tools),
            "requires_human_approval": self.requires_human_approval,
            "evidence_event_id": self.evidence_event_id,
            "endpoint": (
                self.endpoint.to_dict(evidence_event_id=self.evidence_event_id)
                if self.endpoint is not None
                else None
            ),
        }


def classify_surface(url: str, status_code: int | None) -> SurfaceCandidate | None:
    """url과 status_code로부터 SurfaceCandidate를 분류한다.

    status_code가 없거나 200~399 범위 밖이면(오류/미확인 응답) None을
    반환한다 — 정상 응답이 관측된 endpoint만 공격표면 후보로 기록한다.
    """
    if status_code is None or status_code not in REACHABLE_STATUS_RANGE:
        return None

    parsed = urlparse(url)
    path = parsed.path or "/"
    has_query = bool(parsed.query)

    if path == "/":
        return SurfaceCandidate(
            url=url,
            path=path,
            surface_type="root_page",
            attack_potential="low",
            reason="루트 페이지는 애플리케이션 식별과 기본 응답 확인에 사용되는 표면입니다.",
            safe_next_actions=["inspect linked resources", "check discovery hint endpoints"],
        )

    if path in DISCOVERY_HINT_PATHS:
        return SurfaceCandidate(
            url=url,
            path=path,
            surface_type="discovery_hint",
            attack_potential="low",
            reason="경로, 정책, 보안 연락처 등 추가 탐색 힌트를 제공할 수 있는 endpoint입니다.",
            safe_next_actions=["parse discovered paths", "follow read-only linked paths"],
        )

    if path == "/metrics" or path.startswith("/metrics/"):
        return SurfaceCandidate(
            url=url,
            path=path,
            surface_type="exposed_metrics_endpoint",
            attack_potential="medium",
            reason="Prometheus/OpenMetrics 형태의 운영 메트릭이 노출될 수 있는 endpoint입니다.",
            safe_next_actions=[
                "GET metrics endpoint",
                "inspect content type and metrics format markers",
            ],
        )

    if path.startswith("/rest/products/search") or has_query:
        return SurfaceCandidate(
            url=url,
            path=path,
            surface_type="query_input_api",
            attack_potential="medium",
            reason="사용자 입력 query parameter를 받는 API로, 입력 처리 방식 확인 가치가 있습니다.",
            safe_next_actions=[
                "try benign alternate query",
                "compare response structure",
                "observe error behavior safely",
            ],
        )

    if _matches_path_prefix(path, EXPOSED_FILE_INDEX_PATH_PREFIXES) and path.lower().endswith(
        DOCUMENT_CANDIDATE_EXTENSIONS
    ):
        return SurfaceCandidate(
            url=url,
            path=path,
            surface_type="exposed_document_candidate",
            attack_potential="medium",
            reason="공개 파일 목록에서 발견된 read-only 문서 또는 파일 후보입니다.",
            safe_next_actions=[
                "GET selected read-only document",
                "inspect content type and response metadata",
            ],
        )

    if _matches_path_prefix(path, EXPOSED_FILE_INDEX_PATH_PREFIXES):
        return SurfaceCandidate(
            url=url,
            path=path,
            surface_type="exposed_file_index",
            attack_potential="medium",
            reason="파일 목록 또는 문서 노출 가능성이 있는 endpoint입니다.",
            safe_next_actions=["parse linked filenames", "GET selected read-only document paths"],
        )

    return SurfaceCandidate(
        url=url,
        path=path,
        surface_type="generic_endpoint",
        attack_potential="low",
        reason="정상 응답이 관측된 일반 endpoint입니다.",
        safe_next_actions=["record for later analysis"],
    )
