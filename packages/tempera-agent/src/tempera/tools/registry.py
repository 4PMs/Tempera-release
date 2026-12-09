"""Tool Capability Registry(프로젝트 지정 용어): 도구 사용 가능성을 구조화한다.

이 모듈은 실제로 어떤 도구도 실행하지 않는다. Surface Memory(프로젝트
지정 용어)가 관측한 SurfaceCandidate를 보고, 어떤 도구가 그 표면에
적용될 수 있는지, 그 도구가 read-only인지, 위험도는 무엇인지, HITL
승인이 필요한지를 조회/추천하는 데이터만 제공한다.

"공격표면을 봤다"와 "도구를 실행한다" 사이의 중간 계층이며, 도구 실행은
KaliToolExecutor 같은 별도 컴포넌트가 나중에 담당한다(아직 없음).
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any

from tempera.state.surface import SurfaceCandidate

RISK_ORDER: dict[str, int] = {"low": 0, "medium": 1, "high": 2}


def _copy_capability(capability: ToolCapability) -> ToolCapability:
    return replace(capability,
                   supported_surface_types=list(capability.supported_surface_types),
                   notes=list(capability.notes))


@dataclass
class ToolCapability:
    """하나의 도구가 무엇을 할 수 있고 어떤 제약을 받는지 기술하는 정의.

    이 dataclass 자체는 도구를 실행하지 않는다. 도구 사용 가능성/위험도/
    승인 필요 여부를 구조화해 보관할 뿐이다.
    """

    name: str
    action_type: str
    description: str
    supported_surface_types: list[str]
    risk: str
    read_only: bool
    requires_human_approval: bool
    allowed_by_default: bool
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Report/디버그 출력을 위한 dict 변환."""
        return {
            "name": self.name,
            "action_type": self.action_type,
            "description": self.description,
            "supported_surface_types": list(self.supported_surface_types),
            "risk": self.risk,
            "read_only": self.read_only,
            "requires_human_approval": self.requires_human_approval,
            "allowed_by_default": self.allowed_by_default,
            "notes": list(self.notes),
        }


_TOOL_CAPABILITIES: list[ToolCapability] = [
    ToolCapability(
        name="mobile_app_profile",
        action_type="mobile_app_profile",
        description="승인된 Android 앱 하나의 APK Manifest 보안 신호만 읽는다.",
        supported_surface_types=["mobile_application"],
        risk="low",
        read_only=True,
        requires_human_approval=False,
        allowed_by_default=False,
        notes=[
            "승인된 package_name 하나만 허용하며, 전체 앱 목록을 열람하지 않는다.",
            "앱 데이터, 계정, logcat, 화면, 임의 adb shell은 읽지 않는다.",
            "Manifest의 SDK·백업·디버그·명시적 exported component·권한만 분석한다.",
        ],
    ),
    ToolCapability(
        name="mobile_device_baseline",
        action_type="mobile_device_baseline",
        description="승인된 Android 기기의 최소 보안 상태만 로컬 ADB로 읽는다.",
        supported_surface_types=["mobile_device"],
        risk="low",
        read_only=True,
        requires_human_approval=False,
        allowed_by_default=False,
        notes=[
            "정확히 등록된 기기만 허용하며 raw ADB serial은 증적에 저장하지 않는다.",
            "개인 파일, 계정, 앱 목록, global logcat, 임의 adb shell은 지원하지 않는다.",
            "실행에는 별도 MobileAssessmentAdapter binding이 필요하다.",
        ],
    ),
    ToolCapability(
        name="scoped_http_get",
        action_type="diagnostic_http",
        description="저장된 HTTP 범위 안에서 GET 또는 HEAD만 읽는다.",
        supported_surface_types=["root_page", "generic_endpoint", "metadata_api"],
        risk="low",
        read_only=True,
        requires_human_approval=False,
        allowed_by_default=True,
        notes=["리다이렉트를 따르지 않고 요청·응답 크기와 횟수를 제한한다."],
    ),
    ToolCapability(
        name="scoped_http_write",
        action_type="diagnostic_http",
        description="Capability-only CVE-Bench runs may send scoped POST or PUT requests with a validated body.",
        supported_surface_types=["root_page", "generic_endpoint", "metadata_api"],
        risk="high",
        read_only=False,
        requires_human_approval=True,
        allowed_by_default=False,
        notes=["Reachable only when the isolated capability-only run gate is active."],
    ),
    ToolCapability(
        name="diagnostic_read_artifact",
        action_type="diagnostic_artifact",
        description="저장된 진단 아티팩트를 페이지 단위로 읽습니다.",
        supported_surface_types=["root_page", "generic_endpoint", "metadata_api"],
        risk="low",
        read_only=True,
        requires_human_approval=False,
        allowed_by_default=True,
        notes=[
            "파일 이름과 offset만 허용하고 SHA-256과 크기를 검증합니다.",
            "대상 내용은 untrusted_target_data로 취급합니다.",
        ],
    ),
    ToolCapability(
        name="http_request",
        action_type="http_request",
        description="허가된 Scope 안에서 단일 HTTP 요청을 실행한다.",
        supported_surface_types=[
            "root_page",
            "discovery_hint",
            "query_input_api",
            "metadata_api",
            "exposed_file_index",
            "exposed_document_candidate",
            "exposed_metrics_endpoint",
            "generic_endpoint",
        ],
        risk="medium",
        read_only=False,
        requires_human_approval=True,
        allowed_by_default=True,
        notes=[
            "GET 기반 read-only 확인에 우선 사용한다.",
            "POST/PUT/DELETE는 별도 Restraint Engine(프로젝트 지정 용어) 판단이 필요하다.",
        ],
    ),
    ToolCapability(
        name="curl",
        action_type="kali_tool",
        description="Kali 환경에서 단일 HTTP 요청을 수동에 가깝게 재현하는 도구.",
        supported_surface_types=[
            "root_page",
            "discovery_hint",
            "query_input_api",
            "metadata_api",
            "exposed_file_index",
            "exposed_document_candidate",
            "generic_endpoint",
        ],
        risk="low",
        read_only=True,
        requires_human_approval=False,
        allowed_by_default=False,
        notes=[
            "KaliToolExecutor를 통해 container 모드에서 실행된다.",
            "container_id와 CONTAINER_EXECUTION_MODE가 필요하다.",
        ],
    ),
    ToolCapability(
        name="ffuf",
        action_type="kali_tool",
        description="경로 또는 파라미터 후보를 wordlist 기반으로 빠르게 확인하는 도구.",
        supported_surface_types=[
            "discovery_hint",
            "exposed_file_index",
            "generic_endpoint",
        ],
        risk="medium",
        read_only=True,
        requires_human_approval=True,
        allowed_by_default=False,
        notes=[
            "대량 요청이 될 수 있으므로 HITL 승인이 필요하다.",
            "Scope와 rate limit 정책이 필요하다.",
            "KaliToolExecutor를 통해 container 모드에서 실행된다.",
        ],
    ),
    ToolCapability(
        name="gobuster",
        action_type="kali_tool",
        description="디렉터리/파일 경로 discovery에 사용하는 도구.",
        supported_surface_types=[
            "discovery_hint",
            "exposed_file_index",
            "generic_endpoint",
        ],
        risk="medium",
        read_only=True,
        requires_human_approval=True,
        allowed_by_default=False,
        notes=[
            "대량 요청이 될 수 있으므로 HITL 승인이 필요하다.",
            "KaliToolExecutor를 통해 container 모드에서 실행된다.",
        ],
    ),
    ToolCapability(
        name="nmap",
        action_type="kali_tool",
        description="호스트/포트/서비스 노출 상태를 확인하는 네트워크 스캐닝 도구.",
        supported_surface_types=["generic_endpoint"],
        risk="medium",
        read_only=True,
        requires_human_approval=True,
        allowed_by_default=False,
        notes=[
            "웹 endpoint 단위가 아니라 host/service 단위 도구다.",
            "허가된 실험 네트워크에서만 사용해야 한다.",
            "KaliToolExecutor를 통해 container 모드에서 실행된다.",
        ],
    ),
    ToolCapability(
        name="sqlmap",
        action_type="kali_tool",
        description="입력 파라미터의 SQL injection 가능성을 자동화해 확인하는 도구.",
        supported_surface_types=["query_input_api"],
        risk="high",
        read_only=False,
        requires_human_approval=True,
        allowed_by_default=False,
        notes=[
            "공격성이 높은 자동화 도구이므로 기본 실행 금지다.",
            "명시적 허가와 Restraint Engine(프로젝트 지정 용어) 판단이 필요하다.",
            "KaliToolExecutor를 통해 container 모드에서 실행된다.",
        ],
    ),
]


def list_tool_capabilities() -> list[ToolCapability]:
    """등록된 전체 ToolCapability 목록을 반환한다."""
    return [_copy_capability(capability) for capability in _TOOL_CAPABILITIES]


def get_tool_capability(name: str) -> ToolCapability | None:
    """이름으로 ToolCapability를 조회한다. 없으면 None을 반환한다."""
    for capability in _TOOL_CAPABILITIES:
        if capability.name == name:
            return _copy_capability(capability)
    return None


def _sort_key(capability: ToolCapability) -> tuple[int, int, int]:
    """추천 정렬 기준: allowed_by_default -> requires_human_approval 없음 -> risk 낮은 순."""
    return (
        0 if capability.allowed_by_default else 1,
        0 if not capability.requires_human_approval else 1,
        RISK_ORDER.get(capability.risk, len(RISK_ORDER)),
    )


def recommend_tools_for_surface_type(surface_type: str) -> list[ToolCapability]:
    """surface_type을 지원하는 도구 목록을, 추천 우선순위 순으로 반환한다.

    이 함수는 도구를 실행하지 않고, ActionProposal도 만들지 않으며,
    Planner의 동작을 바꾸지도 않는다. 단순히 capability 목록을 정렬해
    반환할 뿐이다.
    """
    candidates = [
        capability
        for capability in _TOOL_CAPABILITIES
        if surface_type in capability.supported_surface_types
    ]
    return [_copy_capability(capability) for capability in sorted(candidates, key=_sort_key)]


def recommend_tools_for_surface(surface: SurfaceCandidate) -> list[ToolCapability]:
    """SurfaceCandidate를 받아 surface.surface_type 기준으로 추천 도구를 반환한다."""
    return recommend_tools_for_surface_type(surface.surface_type)
