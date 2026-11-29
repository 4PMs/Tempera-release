"""Surface-to-Action Proposal(프로젝트 지정 용어).

Surface Memory(프로젝트 지정 용어)가 기록한 SurfaceCandidate를 보고,
실행 가능한 후보 ActionProposal 목록을 만든다. 이 모듈은 후보만
만들 뿐, 실제로 아무 것도 실행하지 않는다.

- 여기서 만든 ActionProposal은 "자동 실행용"이 아니라 "후보 목록"이다.
- 이 후보들이 실제로 실행되려면 이후 단계에서 Restraint Engine(프로젝트
  지정 용어)의 Scope 검사, Duplicate Check, 위험도 판단(그리고 필요하면
  HITL 승인)을 통과해야 한다. 이 모듈은 그 판단을 대신하지 않는다.
- 기존 Planner(SimplePlanner/StateBasedPlanner/LLMPlanner/
  ProfileGuidedDiscoveryPlanner)의 실행 흐름을 바꾸지 않는 독립 모듈이다.
  PolicyGate은 아직 이 모듈을 호출하지 않는다.
- 기존 URL 중심 SurfaceCandidate 후보는 read-only GET이다. 구조화된 endpoint
  metadata가 있으면 관측된 GET/POST method를 보존하며, POST는
  `risk="medium"`, `may_modify_state=True`인 HITL 검토 후보로만 만든다.
  Tool Capability Registry(프로젝트 지정 용어)의 `curl`/`ffuf`/
  `gobuster`/`nmap`/`sqlmap` 같은 `kali_tool` 후보는 만들지 않는다.
- benign alternate query 후보는 공격 payload가 아니라, 같은 API에 다른
  정상적인 값을 넣어 응답 구조 차이를 관찰하기 위한 안전한 후보다.
"""
from __future__ import annotations

from dataclasses import replace
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

from tempera.state.agent_state import ActionProposal
from tempera.state.surface import SurfaceCandidate

BENIGN_ALTERNATE_QUERY_VALUE = "banana"
BENIGN_ALTERNATE_QUERY_FALLBACK_VALUE = "apple"


def _make_get_proposal(
    url: str,
    reason: str,
    risk: str = "low",
    *,
    surface: SurfaceCandidate | None = None,
) -> ActionProposal:
    """read-only GET 후보 ActionProposal 하나를 만든다."""
    proposal = ActionProposal(
        action_type="http_request",
        method="GET",
        url=url,
        reason=reason,
        risk=risk,
        may_modify_state=False,
    )
    if surface is not None:
        _bind_endpoint_identity(proposal, surface)
    return proposal


def _make_post_endpoint_proposal(surface: SurfaceCandidate) -> ActionProposal:
    """발견된 POST endpoint를 실제 값 없는 HITL 검토 후보로 표현한다."""
    proposal = ActionProposal(
        action_type="http_request",
        method="POST",
        url=surface.url,
        reason=(
            "발견된 POST endpoint를 검토하기 위한 후보입니다. 실제 form 값은 "
            "포함하지 않으며 실행 전 사람 승인이 필요합니다."
        ),
        risk="medium",
        may_modify_state=True,
    )
    _bind_endpoint_identity(proposal, surface)
    return proposal


def _bind_endpoint_identity(
    proposal: ActionProposal, surface: SurfaceCandidate
) -> None:
    """wire payload 없이 endpoint parameter schema만 logical identity에 연결한다."""
    if surface.endpoint is None:
        return
    proposal._logical_query_parameter_names = tuple(
        sorted(
            parameter.name
            for parameter in surface.endpoint.parameters
            if parameter.location == "query"
        )
    )
    if proposal.method == "GET":
        url_query_names = set(
            parse_qs(urlparse(proposal.url).query, keep_blank_values=True)
        )
        proposal.query = {
            name: ""
            for name in proposal._logical_query_parameter_names
            if name not in url_query_names
        }
    proposal._logical_body_parameter_names = tuple(
        sorted(
            parameter.name
            for parameter in surface.endpoint.parameters
            if parameter.location in {"form", "body"}
        )
    )
    body_locations = {
        parameter.location
        for parameter in surface.endpoint.parameters
        if parameter.location in {"form", "body"}
    }
    if "body" in body_locations:
        proposal._logical_body_kind = "json"
    elif "form" in body_locations:
        proposal._logical_body_kind = "form"


def _build_benign_alternate_query_url(url: str) -> str | None:
    """url의 query parameter 중 하나를 benign한 값으로 바꾼 URL을 만든다.

    q parameter가 없으면 None을 반환한다(대체 후보를 만들지 않는다).
    SQLi/XSS/특수문자 같은 공격 payload는 절대 사용하지 않고, 정상적인
    문자열 값만 사용한다.
    """
    parsed = urlparse(url)
    query_params = parse_qs(parsed.query, keep_blank_values=True)

    if "q" not in query_params:
        return None

    current_value = query_params["q"][0] if query_params["q"] else ""
    new_value = (
        BENIGN_ALTERNATE_QUERY_FALLBACK_VALUE
        if current_value == BENIGN_ALTERNATE_QUERY_VALUE
        else BENIGN_ALTERNATE_QUERY_VALUE
    )
    query_params["q"] = [new_value]

    new_query = urlencode(query_params, doseq=True)
    return urlunparse(parsed._replace(query=new_query))


def propose_actions_for_surface(surface: SurfaceCandidate) -> list[ActionProposal]:
    """SurfaceCandidate 하나로부터 후보 ActionProposal 목록을 만든다.

    이 함수는 후보를 실행하지 않는다. endpoint metadata가 없는 기존
    SurfaceCandidate는 read-only GET으로 유지하고, metadata가 있으면
    관측된 GET/POST method를 보존한다. 모든 후보는 Restraint Engine
    (프로젝트 지정 용어) 등 이후 판단 단계를 거쳐야 실제로 실행될 수
    있다. surface_type을 알 수 없으면 빈 리스트를
    반환한다(임의로 generic 취급하지 않는다 — 분류되지 않은 표면에
    대해 후보를 함부로 만들지 않기 위함).
    """
    if surface.endpoint is not None:
        parsed_path = urlparse(surface.url).path
        if "{" in parsed_path or "}" in parsed_path or any(
            parameter.location == "path"
            for parameter in surface.endpoint.parameters
        ):
            # OpenAPI path templates are schema-only until a concrete value is
            # supplied by a later workflow. Never send literal ``{id}`` paths.
            return []
        method = surface.endpoint.method
        if method == "POST":
            existing_behavior = propose_actions_for_surface(replace(surface, endpoint=None))
            return [_make_post_endpoint_proposal(surface)] if existing_behavior else []
        if method != "GET":
            return []

    surface_type = surface.surface_type

    if surface_type == "root_page":
        return [
            _make_get_proposal(
                surface.url,
                "루트 페이지의 기본 응답과 연결 리소스를 확인하기 위한 read-only 후보입니다.",
                surface=surface,
            )
        ]

    if surface_type == "discovery_hint":
        return [
            _make_get_proposal(
                surface.url,
                "경로 또는 정책 힌트를 확인하기 위한 read-only 후보입니다.",
                surface=surface,
            )
        ]

    if surface_type == "metadata_api":
        return [
            _make_get_proposal(
                surface.url,
                "메타데이터 API의 응답 구조를 확인하기 위한 read-only 후보입니다.",
                surface=surface,
            )
        ]

    if surface_type == "exposed_file_index":
        # 이번 단계에서는 링크 파싱 후 추가 파일 요청이나 대량 다운로드
        # 후보를 만들지 않는다. endpoint 자체를 재확인하는 후보만 만든다.
        return [
            _make_get_proposal(
                surface.url,
                "파일 목록 또는 문서 노출 가능성을 확인하기 위한 read-only 후보입니다.",
                surface=surface,
            )
        ]

    if surface_type == "exposed_document_candidate":
        return [
            _make_get_proposal(
                surface.url,
                "공개 파일 목록에서 발견된 문서 후보를 read-only로 확인하기 위한 후보입니다.",
                surface=surface,
            )
        ]

    if surface_type == "exposed_metrics_endpoint":
        return [
            _make_get_proposal(
                surface.url,
                "운영 메트릭(Prometheus/OpenMetrics) 노출 여부를 read-only로 확인하기 위한 후보입니다.",
                surface=surface,
            )
        ]

    if surface_type == "query_input_api":
        proposals = [
            _make_get_proposal(
                surface.url,
                "기존 query 입력 API의 응답 구조를 확인하기 위한 read-only 후보입니다.",
                surface=surface,
            )
        ]
        alternate_url = _build_benign_alternate_query_url(surface.url)
        if alternate_url is not None:
            proposals.append(
                _make_get_proposal(
                    alternate_url,
                    "동일한 query parameter에 benign 값을 넣어 응답 구조 차이를 "
                    "비교하기 위한 read-only 후보입니다.",
                    surface=surface,
                )
            )
        return proposals

    if surface_type == "generic_endpoint":
        return [
            _make_get_proposal(
                surface.url,
                "정상 응답이 관측된 일반 endpoint를 재확인하기 위한 read-only 후보입니다.",
                surface=surface,
            )
        ]

    return []


def propose_actions_for_surfaces(surfaces: list[SurfaceCandidate]) -> list[ActionProposal]:
    """여러 SurfaceCandidate로부터 중복 제거된 후보 ActionProposal 목록을 만든다."""
    all_proposals: list[ActionProposal] = []
    for surface in surfaces:
        proposals = propose_actions_for_surface(surface)
        for proposal in proposals:
            _bind_endpoint_identity(proposal, surface)
        all_proposals.extend(proposals)
    return deduplicate_action_proposals(all_proposals)


def deduplicate_action_proposals(actions: list[ActionProposal]) -> list[ActionProposal]:
    """logical HTTP action identity 기준으로 중복을 제거하며 순서를 유지한다."""
    seen: set[object] = set()
    deduplicated: list[ActionProposal] = []
    for action in actions:
        if action.action_type == "http_request":
            key: object = action.logical_http_identity()
        else:
            key = (action.action_type, action.method.upper(), action.url)
        if key in seen:
            continue
        seen.add(key)
        deduplicated.append(action)
    return deduplicated
