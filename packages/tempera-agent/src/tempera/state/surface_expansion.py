"""Response-driven Surface Expansion(프로젝트 지정 용어): HTTP 응답 데이터에서
새 read-only surface 후보를 추출하는 모듈.

이 모듈은 실제 공격을 수행하지 않는다. Agent가 단순히 미리 정해둔 URL
목록만 순회하는 것이 아니라, 실제 응답 안의 링크/경로/힌트를 바탕으로
다음에 확인해볼 만한 후보를 "발견"하는 역할만 한다. 새 HTTP 요청을
만들거나 실행하지 않으며, 추출된 후보를 자동으로 실행하지도 않는다.

추출된 후보(SurfaceExpansionCandidate)가 실제로 실행되려면 이후
Restraint Engine(프로젝트 지정 용어), Duplicate Check, Safe Action
Selection(프로젝트 지정 용어) 등을 모두 거쳐야 한다. 이 모듈은 그 판단을
전혀 대신하지 않는다.

body_preview 같은 큰 원문은 절대 State/Report에 그대로 저장하지 않는다 —
여기서 만드는 SurfaceExpansionCandidate는 discovered_url/reason/source_type과
실제 값이 제거된 endpoint/parameter schema 정도의 작은 요약만 담는다.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any, ClassVar
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse

from tempera.state.openapi_discovery import discover_openapi_endpoints
from tempera.state.surface import (
    EndpointMetadata,
    EndpointParameter,
    SurfaceCandidate,
    classify_surface,
)
from tempera.state.web_url import (
    HttpActionIdentity,
    logical_http_action_identity,
    normalize_web_url,
    web_url_without_query_values,
)

REACHABLE_STATUS_RANGE = range(200, 400)
MAX_HTML_LINKS = 20
MAX_HTML_FORMS = 20
MAX_FORM_PARAMETERS = 100
MAX_ROBOTS_PATHS = 100
MAX_ROBOTS_SITEMAPS = 20
MAX_SITEMAP_LOCATIONS = 100
MAX_SITEMAP_BODY_CHARS = 512 * 1024
MAX_SURFACE_EXPANSION_CANDIDATES = 256
DISALLOWED_LINK_SCHEMES = ("javascript:", "mailto:", "data:")
FORM_CONTENT_TYPES = frozenset(
    {
        "application/x-www-form-urlencoded",
        "multipart/form-data",
        "text/plain",
    }
)

_ROBOTS_PATH_PATTERN = re.compile(
    r'^(?:Disallow|Allow)\s*:\s*(\S+)', re.IGNORECASE | re.MULTILINE
)
_ROBOTS_SITEMAP_PATTERN = re.compile(
    r"^Sitemap\s*:\s*(\S+)", re.IGNORECASE | re.MULTILINE
)
_SITEMAP_LOC_PATTERN = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>", re.IGNORECASE)


@dataclass
class SurfaceExpansionCandidate:
    """HTTP 응답에서 발견된, 아직 시도하지 않은 read-only 탐색 후보.

    이 dataclass 자체는 아무 것도 실행하지 않는다. "이 URL에서 이런
    이유로 이 새 URL을 발견했다"는 사실만 구조화해 기록할 뿐이다.
    """

    source_url: str
    discovered_url: str
    path: str
    reason: str
    source_type: str
    evidence_event_id: str | None = None
    promoted_to_surface: bool = False
    redirect_hops: int = 0
    discovery_depth: int = 1
    endpoint: EndpointMetadata | None = None

    def identity_key(self) -> HttpActionIdentity:
        return endpoint_discovery_identity(self.discovered_url, self.endpoint)

    def to_dict(self) -> dict[str, Any]:
        """Report/State 직렬화를 위한 dict 변환."""
        return {
            "source_url": self.source_url,
            "discovered_url": self.discovered_url,
            "path": self.path,
            "reason": self.reason,
            "source_type": self.source_type,
            "evidence_event_id": self.evidence_event_id,
            "promoted_to_surface": self.promoted_to_surface,
            "redirect_hops": self.redirect_hops,
            "discovery_depth": self.discovery_depth,
            "endpoint": (
                self.endpoint.to_dict(evidence_event_id=self.evidence_event_id)
                if self.endpoint is not None
                else None
            ),
        }


@dataclass(frozen=True)
class HTMLReferenceDiscovery:
    raw_url: str
    source_type: str


@dataclass(frozen=True)
class HTMLFormControlDiscovery:
    name: str
    input_type: str
    hidden: bool
    value_present: bool
    required: bool


@dataclass(frozen=True)
class HTMLFormDiscovery:
    raw_action: str
    method: str
    content_type: str
    controls: tuple[HTMLFormControlDiscovery, ...]


@dataclass
class HTMLSurfaceDiscovery:
    references: list[HTMLReferenceDiscovery]
    forms: list[HTMLFormDiscovery]


class HTMLSurfaceParser(HTMLParser):
    """링크와 form control 구조만 추출하는 공용 표준 HTML parser."""

    _REFERENCE_ATTRS: ClassVar[dict[str, tuple[str, str]]] = {
        "a": ("href", "html_link"),
        "link": ("href", "html_link_tag"),
        "script": ("src", "html_script"),
        "img": ("src", "html_img"),
    }

    def __init__(self) -> None:
        super().__init__()
        self.references: list[HTMLReferenceDiscovery] = []
        self.forms: list[HTMLFormDiscovery] = []
        self._form_action = ""
        self._form_method: str | None = None
        self._form_content_type = "application/x-www-form-urlencoded"
        self._form_controls: list[HTMLFormControlDiscovery] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_dict = dict(attrs)
        reference_spec = self._REFERENCE_ATTRS.get(tag)
        if reference_spec is not None:
            attribute_name, source_type = reference_spec
            raw_url = attrs_dict.get(attribute_name)
            if raw_url:
                self.references.append(
                    HTMLReferenceDiscovery(raw_url=raw_url, source_type=source_type)
                )
            return

        if tag == "form":
            self._finalize_form()
            self._form_action = (attrs_dict.get("action") or "").strip()
            self._form_method = (attrs_dict.get("method") or "GET").strip().upper()
            raw_content_type = (attrs_dict.get("enctype") or "").strip().lower()
            self._form_content_type = (
                raw_content_type
                if raw_content_type in FORM_CONTENT_TYPES
                else "application/x-www-form-urlencoded"
            )
            self._form_controls = []
            return

        if tag not in {"input", "select", "textarea"} or self._form_method is None:
            return
        name = (attrs_dict.get("name") or "").strip()
        if not name:
            return
        if tag == "input":
            input_type = (attrs_dict.get("type") or "text").strip().lower()
        else:
            input_type = tag
        self._form_controls.append(
            HTMLFormControlDiscovery(
                name=name,
                input_type=input_type,
                hidden=tag == "input" and input_type == "hidden",
                value_present="value" in attrs_dict,
                required="required" in attrs_dict,
            )
        )

    def handle_startendtag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if tag == "form":
            self._finalize_form()

    def finish(self) -> HTMLSurfaceDiscovery:
        self._finalize_form()
        return HTMLSurfaceDiscovery(references=self.references, forms=self.forms)

    def _finalize_form(self) -> None:
        if self._form_method is None:
            return
        self.forms.append(
            HTMLFormDiscovery(
                raw_action=self._form_action,
                method=self._form_method,
                content_type=self._form_content_type,
                controls=tuple(self._form_controls),
            )
        )
        self._form_action = ""
        self._form_method = None
        self._form_content_type = "application/x-www-form-urlencoded"
        self._form_controls = []


def parse_html_surface(body: str) -> HTMLSurfaceDiscovery:
    """잘못된 HTML도 가능한 범위까지 파싱하고 네트워크 요청은 만들지 않는다."""
    parser = HTMLSurfaceParser()
    try:
        parser.feed(body)
        parser.close()
    except Exception:  # noqa: BLE001 - malformed HTML은 발견 실패로만 처리한다.
        return parser.finish()
    return parser.finish()


def response_analysis_body(result: Any) -> str:
    """Return the bounded in-memory response text used by discovery consumers."""
    analysis_body_preview = getattr(result, "analysis_body_preview", None)
    if analysis_body_preview:
        return str(analysis_body_preview)
    response = getattr(result, "response", None) or {}
    return str(response.get("body_preview") or "")


def same_origin(url_a: str, url_b: str) -> bool:
    """두 URL이 같은 origin(scheme + host + port)인지 확인한다.

    Response-driven Surface Expansion(프로젝트 지정 용어)이 발견한 후보를
    attack_surfaces로 승격할지 판단할 때 쓰인다. 이 함수는 Restraint
    Engine(프로젝트 지정 용어)의 Scope 판단을 대체하지 않는다 — 단지
    fonts.googleapis.com 같은 외부 CDN/noisy 링크가 attack_surfaces에
    섞여 들어가지 않도록 막는 좁은 필터일 뿐이다. 최종 실행 허용 여부는
    여전히 Restraint Engine의 Scope 검사가 결정한다.
    """
    try:
        parsed_a = urlparse(normalize_web_url(url_a))
        parsed_b = urlparse(normalize_web_url(url_b))
    except ValueError:
        return False

    def _resolved_port(parsed) -> int | None:
        try:
            if parsed.port is not None:
                return parsed.port
        except ValueError:
            return None
        return {"http": 80, "https": 443}.get(parsed.scheme)

    return (
        parsed_a.scheme == parsed_b.scheme
        and parsed_a.hostname == parsed_b.hostname
        and _resolved_port(parsed_a) == _resolved_port(parsed_b)
    )


def _is_allowed_link(url: str) -> bool:
    """javascript:/mailto:/data: 같은 실행 불가능한 링크를 걸러낸다."""
    lowered = url.strip().lower()
    return not lowered.startswith(DISALLOWED_LINK_SCHEMES)


def _to_absolute_http_url(base_url: str, candidate: str) -> str | None:
    """candidate를 base_url 기준 절대 URL로 변환한다.

    http/https가 아닌 결과는 None을 반환해 걸러낸다.
    """
    try:
        absolute = urljoin(base_url, candidate.strip())
        parsed = urlparse(absolute)
        port = parsed.port
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https"):
        return None
    if parsed.hostname is None or parsed.username is not None or parsed.password is not None:
        return None
    if port is not None and not 0 < port <= 65535:
        return None
    return absolute


def endpoint_discovery_identity(
    url: str, endpoint: EndpointMetadata | None
) -> HttpActionIdentity:
    """발견 후보의 값 없는 method/URL/parameter identity를 만든다."""
    method = endpoint.method if endpoint is not None else "GET"
    url_query_counts = Counter(
        name for name, _ in parse_qsl(urlparse(url).query, keep_blank_values=True)
    )
    endpoint_query_counts: Counter[str] = Counter()
    form_body = {}
    json_body = {}
    if endpoint is not None:
        endpoint_query_counts.update(
            parameter.name
            for parameter in endpoint.parameters
            if parameter.location == "query"
        )
        form_body = {
            parameter.name: ""
            for parameter in endpoint.parameters
            if parameter.location == "form"
        }
        json_body = {
            parameter.name: ""
            for parameter in endpoint.parameters
            if parameter.location == "body"
        }
    if json_body:
        body_kind = "json"
        body = json_body
    elif form_body:
        body_kind = "form"
        body = form_body
    else:
        body_kind = "none"
        body = None
    query_counts = url_query_counts | endpoint_query_counts
    identity_url = web_url_without_query_values(url)
    if query_counts:
        parsed_identity_url = urlparse(identity_url)
        identity_url = urlunparse(
            parsed_identity_url._replace(
                query=urlencode(
                    [(name, "") for name in sorted(query_counts.elements())]
                )
            )
        )
    return logical_http_action_identity(
        method=method,
        url=identity_url,
        query={},
        body_kind=body_kind,
        body=body,
        session_ref=None,
    )


def _looks_like_html(content_type: str | None, body_preview: str) -> bool:
    if content_type and "text/html" in content_type.lower():
        return True
    stripped = body_preview.lstrip().lower()
    return stripped.startswith(("<!doctype html", "<html"))


def _extract_html_candidates(
    action: Any, body_preview: str
) -> list[SurfaceExpansionCandidate]:
    """body_preview에서 link와 form 구조를 제한적으로 추출한다."""
    candidates: list[SurfaceExpansionCandidate] = []
    seen_links: set[HttpActionIdentity] = set()
    link_counts: Counter[str] = Counter()
    discovery = parse_html_surface(body_preview)

    for reference in discovery.references:
        if reference.source_type not in {"html_link", "html_link_tag", "html_script"}:
            continue
        raw_link = reference.raw_url.strip()
        if not raw_link or not _is_allowed_link(raw_link):
            continue

        absolute_url = _to_absolute_http_url(action.url, raw_link)
        if absolute_url is None:
            continue

        endpoint = None
        if reference.source_type in {"html_link", "html_link_tag"}:
            seen_parameter_names: set[str] = set()
            parameters: list[EndpointParameter] = []
            for name, _ in parse_qsl(
                urlparse(absolute_url).query, keep_blank_values=True
            ):
                if not name or name in seen_parameter_names:
                    continue
                seen_parameter_names.add(name)
                parameters.append(
                    EndpointParameter(
                        name=name,
                        location="query",
                        value_present=True,
                    )
                )
            endpoint = EndpointMetadata(
                method="GET",
                discovery_source="html_link",
                parameters=parameters,
            )

        try:
            link_identity = endpoint_discovery_identity(absolute_url, endpoint)
        except ValueError:
            continue
        if link_identity in seen_links:
            continue
        if link_counts[reference.source_type] >= MAX_HTML_LINKS:
            continue
        seen_links.add(link_identity)
        link_counts[reference.source_type] += 1

        candidates.append(
            SurfaceExpansionCandidate(
                source_url=action.url,
                discovered_url=absolute_url,
                path=urlparse(absolute_url).path or "/",
                reason=(
                    "Discovered script source in HTML response."
                    if reference.source_type == "html_script"
                    else "Discovered href link in HTML response."
                ),
                source_type=reference.source_type,
                endpoint=endpoint,
            )
        )

    seen_forms: set[tuple[str, str, tuple[tuple[str, str], ...]]] = set()
    for form in discovery.forms[:MAX_HTML_FORMS]:
        if form.method not in {"GET", "POST"}:
            continue
        if form.raw_action and not _is_allowed_link(form.raw_action):
            continue
        absolute_url = _to_absolute_http_url(action.url, form.raw_action)
        if absolute_url is None:
            continue
        parsed_action = urlparse(absolute_url)
        action_query_parameters = [
            EndpointParameter(
                name=name,
                location="query",
                value_present=True,
            )
            for name in dict.fromkeys(
                name
                for name, _ in parse_qsl(
                    parsed_action.query, keep_blank_values=True
                )
                if name
            )
        ]
        absolute_url = urlunparse(parsed_action._replace(query="", fragment=""))
        location = "query" if form.method == "GET" else "form"
        controls = form.controls[:MAX_FORM_PARAMETERS]
        form_key = (
            form.method,
            absolute_url,
            tuple((control.name, control.input_type) for control in controls),
        )
        if form_key in seen_forms:
            continue
        seen_forms.add(form_key)
        parameters = action_query_parameters + [
            EndpointParameter(
                name=control.name,
                location=location,
                input_type=control.input_type,
                required=control.required,
                hidden=control.hidden,
                value_present=control.value_present,
            )
            for control in controls
        ]
        candidates.append(
            SurfaceExpansionCandidate(
                source_url=action.url,
                discovered_url=absolute_url,
                path=urlparse(absolute_url).path or "/",
                reason="Discovered HTML form endpoint and parameter schema.",
                source_type="html_form",
                endpoint=EndpointMetadata(
                    method=form.method,
                    content_type=(
                        form.content_type
                        if form.method == "POST"
                        else None
                    ),
                    parameters=parameters,
                    discovery_source="html_form",
                ),
            )
        )

    return candidates


def _value_free_get_endpoint(
    url: str, discovery_source: str
) -> tuple[str, EndpointMetadata | None]:
    """GET 후보 URL 값은 제거하고 query parameter schema만 보존한다."""
    parsed = urlparse(url)
    parameter_names = sorted(
        {name for name, _ in parse_qsl(parsed.query, keep_blank_values=True) if name}
    )
    value_free_url = web_url_without_query_values(url)
    endpoint = None
    if parameter_names:
        endpoint = EndpointMetadata(
            method="GET",
            parameters=[
                EndpointParameter(
                    name=name,
                    location="query",
                    value_present=True,
                )
                for name in parameter_names
            ],
            discovery_source=discovery_source,
        )
    return value_free_url, endpoint


def _extract_robots_paths(action: Any, body_preview: str) -> list[SurfaceExpansionCandidate]:
    """robots.txt의 Disallow/Allow 경로를 후보로 추출한다."""
    if urlparse(action.url).path != "/robots.txt":
        return []

    candidates: list[SurfaceExpansionCandidate] = []
    seen: set[HttpActionIdentity] = set()

    for match in _ROBOTS_PATH_PATTERN.finditer(body_preview):
        if len(candidates) >= MAX_ROBOTS_PATHS:
            break
        raw_path = match.group(1).strip()
        if not raw_path or raw_path == "*":
            continue

        absolute_url = _to_absolute_http_url(action.url, raw_path)
        if absolute_url is None:
            continue
        value_free_url, endpoint = _value_free_get_endpoint(
            absolute_url, "robots_path"
        )
        key = endpoint_discovery_identity(value_free_url, endpoint)
        if key in seen:
            continue
        seen.add(key)

        candidates.append(
            SurfaceExpansionCandidate(
                source_url=web_url_without_query_values(action.url),
                discovered_url=value_free_url,
                path=urlparse(value_free_url).path or "/",
                reason="Discovered path in robots.txt.",
                source_type="robots_path",
                endpoint=endpoint,
            )
        )

    return candidates


def _extract_robots_sitemaps(
    action: Any, body_preview: str
) -> list[SurfaceExpansionCandidate]:
    """robots.txt의 명시적 Sitemap 지시자를 제한적으로 추출한다."""
    if urlparse(action.url).path != "/robots.txt":
        return []

    candidates: list[SurfaceExpansionCandidate] = []
    seen: set[HttpActionIdentity] = set()
    for match in _ROBOTS_SITEMAP_PATTERN.finditer(body_preview):
        if len(candidates) >= MAX_ROBOTS_SITEMAPS:
            break
        raw_url = match.group(1).strip()
        if not raw_url or not _is_allowed_link(raw_url):
            continue
        absolute_url = _to_absolute_http_url(action.url, raw_url)
        if absolute_url is None:
            continue
        value_free_url, endpoint = _value_free_get_endpoint(
            absolute_url, "robots_sitemap"
        )
        if endpoint is None:
            endpoint = EndpointMetadata(
                method="GET", discovery_source="robots_sitemap"
            )
        identity = endpoint_discovery_identity(value_free_url, endpoint)
        if identity in seen:
            continue
        seen.add(identity)
        candidates.append(
            SurfaceExpansionCandidate(
                source_url=web_url_without_query_values(action.url),
                discovered_url=value_free_url,
                path=urlparse(value_free_url).path or "/",
                reason="Discovered Sitemap directive in robots.txt.",
                source_type="robots_sitemap",
                endpoint=endpoint,
            )
        )
    return candidates


def _extract_sitemap_locations(
    action: Any, content_type: str | None, body_preview: str
) -> list[SurfaceExpansionCandidate]:
    """sitemap.xml(또는 xml 응답)에서 <loc> 값을 후보로 추출한다."""
    is_sitemap_path = urlparse(action.url).path == "/sitemap.xml"
    is_xml_content_type = bool(content_type and "xml" in content_type.lower())
    if not is_sitemap_path and not is_xml_content_type:
        return []

    candidates: list[SurfaceExpansionCandidate] = []
    seen: set[HttpActionIdentity] = set()
    bounded_body = body_preview[:MAX_SITEMAP_BODY_CHARS]
    is_sitemap_index = "<sitemapindex" in bounded_body.lower()
    source_type = "sitemap_index" if is_sitemap_index else "sitemap_path"

    for match in _SITEMAP_LOC_PATTERN.finditer(bounded_body):
        if len(candidates) >= MAX_SITEMAP_LOCATIONS:
            break
        raw_loc = match.group(1).strip()
        if not raw_loc:
            continue

        absolute_url = _to_absolute_http_url(action.url, raw_loc)
        if absolute_url is None:
            continue
        value_free_url, endpoint = _value_free_get_endpoint(
            absolute_url, source_type
        )
        if endpoint is None:
            endpoint = EndpointMetadata(method="GET", discovery_source=source_type)
        key = endpoint_discovery_identity(value_free_url, endpoint)
        if key in seen:
            continue
        seen.add(key)

        candidates.append(
            SurfaceExpansionCandidate(
                source_url=web_url_without_query_values(action.url),
                discovered_url=value_free_url,
                path=urlparse(value_free_url).path or "/",
                reason="Discovered <loc> entry in sitemap.xml.",
                source_type=source_type,
                endpoint=endpoint,
            )
        )

    return candidates


def _extract_openapi_operations(
    action: Any, content_type: str | None, body_preview: str
) -> list[SurfaceExpansionCandidate]:
    """이미 가져온 명시적 OpenAPI 문서에서 operation 후보만 등록한다."""
    candidates: list[SurfaceExpansionCandidate] = []
    for discovered in discover_openapi_endpoints(
        action.url, content_type, body_preview
    ):
        candidates.append(
            SurfaceExpansionCandidate(
                source_url=web_url_without_query_values(action.url),
                discovered_url=discovered.url,
                path=urlparse(discovered.url).path or "/",
                reason="Discovered operation in an explicit OpenAPI document.",
                source_type="openapi_operation",
                endpoint=discovered.endpoint,
            )
        )
    return candidates


def extract_json_field_hints(response: dict[str, Any]) -> list[str]:
    """JSON 응답의 top-level field 이름만 짧은 힌트 문자열로 만든다.

    SurfaceExpansionCandidate를 만들지 않고, discovered_hints류의 짧은
    문자열 목록만 반환한다. response_json_fields가 있으면 그것을 우선
    쓰고, 없으면 body_preview를 최소한으로만 파싱해 top-level key만
    본다. body 원문은 반환값에 포함하지 않는다.
    """
    content_type = response.get("content_type") or ""
    if "application/json" not in content_type.lower():
        return []

    fields = response.get("response_json_fields")
    if fields:
        return [str(f) for f in fields]

    body_preview = response.get("body_preview") or ""
    try:
        import json

        parsed = json.loads(body_preview)
    except (ValueError, TypeError):
        return []

    if isinstance(parsed, dict):
        return list(parsed.keys())
    return []


def expand_surfaces_from_http_result(
    action: Any,
    result: Any,
    evidence_event_id: str | None = None,
) -> list[SurfaceExpansionCandidate]:
    """HTTP 실행 결과를 보고 새 surface 후보를 추출한다.

    실제 요청을 보내지 않고, State를 mutate하지 않는다. status_code가
    200~399가 아니거나 response body(및 body_preview)가 없으면 빈
    리스트를 반환한다. result는 duck typing으로 다룬다(agent_state.py와
    동일한 이유로 http_executor.py를 직접 import하지 않는다).

    Expansion-aware Response Capture(프로젝트 지정 용어): 추출 대상
    body 텍스트는 `result.analysis_body_preview`(있고 비어있지 않으면)를
    우선 사용하고, 없으면 기존처럼 `response["body_preview"]`로
    fallback한다. `analysis_body_preview`는 body_preview보다 더 긴
    분석 전용 샘플이며(HttpExecutor가 채운다), 이 함수는 그 값을 읽기만
    할 뿐 State/Report에 그대로 옮기지 않는다 — 여기서 만드는
    SurfaceExpansionCandidate는 여전히 discovered_url/reason/
    source_type/evidence_event_id 정도의 작은 요약만 담는다.
    """
    if getattr(result, "error", None):
        return []

    response = getattr(result, "response", None) or {}
    status_code = response.get("status_code")
    if status_code is None or status_code not in REACHABLE_STATUS_RANGE:
        return []

    # A Location is a discovery hint, never an implicit second network request.
    # Non-read-only requests must not be silently rewritten into a GET on 30x.
    if status_code in (301, 302, 303, 307, 308):
        if action.method != "GET":
            return []
        location = next((v for k, v in response.get("headers", {}).items()
                         if k.lower() == "location"), None)
        if isinstance(location, str) and location.strip() and _is_allowed_link(location):
            try:
                target = _to_absolute_http_url(action.url, location.strip())
                if target and urlparse(target).hostname and target != action.url:
                    value_free_target, endpoint = _value_free_get_endpoint(
                        target, "http_redirect"
                    )
                    return [SurfaceExpansionCandidate(
                        source_url=web_url_without_query_values(action.url),
                        discovered_url=value_free_target,
                        path=urlparse(value_free_target).path or "/", reason="HTTP redirect Location header.",
                        source_type="http_redirect", evidence_event_id=evidence_event_id,
                        endpoint=endpoint,
                    )]
            except ValueError:
                pass
        return []

    body_preview = response_analysis_body(result)
    if not body_preview:
        return []

    content_type = response.get("content_type")

    candidates: list[SurfaceExpansionCandidate] = []

    if _looks_like_html(content_type, body_preview):
        candidates.extend(_extract_html_candidates(action, body_preview))

    candidates.extend(_extract_robots_paths(action, body_preview))
    candidates.extend(_extract_robots_sitemaps(action, body_preview))
    candidates.extend(_extract_sitemap_locations(action, content_type, body_preview))
    candidates.extend(_extract_openapi_operations(action, content_type, body_preview))
    candidates = candidates[:MAX_SURFACE_EXPANSION_CANDIDATES]

    if evidence_event_id is not None:
        for candidate in candidates:
            candidate.evidence_event_id = evidence_event_id

    return candidates


def expansion_candidate_to_surface(candidate: SurfaceExpansionCandidate) -> SurfaceCandidate:
    """SurfaceExpansionCandidate를 기존 SurfaceCandidate로 변환한다.

    classify_surface(discovered_url, 200)를 재사용해 기존 surface_type
    분류 규칙을 그대로 따른다. classify_surface가 None을 반환하는
    경우는 없지만(200을 항상 넘기므로), 방어적으로 generic_endpoint/low로
    대체한다.
    """
    surface = classify_surface(candidate.discovered_url, 200)
    if surface is not None:
        surface.evidence_event_id = candidate.evidence_event_id
        surface.endpoint = candidate.endpoint
        return surface

    return SurfaceCandidate(
        url=candidate.discovered_url,
        path=candidate.path,
        surface_type="generic_endpoint",
        attack_potential="low",
        reason=candidate.reason,
        safe_next_actions=["record for later analysis"],
        evidence_event_id=candidate.evidence_event_id,
        endpoint=candidate.endpoint,
    )
