"""Open-ended Response-driven Expansion(프로젝트 지정 용어).

Open-ended Read-only Assessment Mode 전용 확장 추출 모듈이다. HTML 구문
분석은 `tempera/state/surface_expansion.py`의 공용 표준 parser를 재사용하고,
open-ended mode 전용 후보 분류와 policy 처리는 이 모듈에 유지한다.

이 모듈은 실제 공격을 수행하지 않는다. HTTP 응답 본문에서 다음 read-only
탐색 후보(링크/스크립트/이미지/폼/robots 지시자/sitemap 항목/plain text
안의 URL)를 "발견"할 뿐이며, 새 HTTP 요청을 만들거나 실행하지 않는다.
발견된 후보가 실제로 실행되려면 여전히 Restraint Engine과
OpenEndedReadonlyPlanner의 Surface-to-Policy Mapping 판단을 모두 거쳐야
한다.

이 모듈은 특정 제품의 challenge-specific endpoint를
하드코딩하지 않는다. HTML 태그/robots 지시자/sitemap 포맷은 어떤 웹
서비스에도 적용되는 일반적인 파싱 규칙일 뿐이다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qsl, urljoin, urlparse, urlunparse

from tempera.state.surface_expansion import parse_html_surface, response_analysis_body
from tempera.state.web_url import (
    HttpActionIdentity,
    logical_http_action_identity,
    web_url_without_query_values,
)

DEFAULT_SCHEME_PORTS = {"http": 80, "https": 443}

# javascript:/mailto:/data:/tel: 같은 실행 불가능한 스킴은 후보에서 제외한다.
DISALLOWED_LINK_SCHEMES = ("javascript:", "mailto:", "data:", "tel:")

# 한 응답에서 너무 많은 후보를 뽑아 report/State가 비대해지지 않도록 제한한다.
MAX_CANDIDATES_PER_RESPONSE = 40

_ROBOTS_DIRECTIVE_PATTERN = re.compile(
    r"^(?:Disallow|Allow)\s*:\s*(\S+)", re.IGNORECASE | re.MULTILINE
)
_ROBOTS_SITEMAP_PATTERN = re.compile(
    r"^Sitemap\s*:\s*(\S+)", re.IGNORECASE | re.MULTILINE
)
_SITEMAP_LOC_PATTERN = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>", re.IGNORECASE)
_ABSOLUTE_URL_PATTERN = re.compile(r"https?://[^\s\"'<>]+")
# "/path" 형태의 read-only 후보. 최소 2글자 이상, 공백/따옴표/꺾쇠로 끊는다.
_ABSOLUTE_PATH_PATTERN = re.compile(r"(?<![\w./])(/[A-Za-z0-9_][A-Za-z0-9_\-./]*)")


@dataclass
class OpenEndedExpansionCandidate:
    """Open-ended Response-driven Expansion이 발견한 read-only 탐색 후보.

    이 dataclass 자체는 아무 것도 실행하지 않는다. "이 응답에서 이런
    이유로 이 URL을 발견했고, scope/policy 판단 결과 이렇게 분류했다"는
    사실만 구조화해 기록한다.
    """

    source_url: str
    discovered_url: str
    path: str
    source_type: str
    reason: str
    method: str = "GET"
    query_parameter_names: tuple[str, ...] = ()
    body_parameter_names: tuple[str, ...] = ()
    evidence_event_id: str | None = None
    in_scope: bool = False
    promoted_to_surface: bool = False
    surface_type: str = "unknown"
    policy: str = "review_recommended"
    executable: bool = False
    discovery_depth: int = 1

    def identity_key(self) -> HttpActionIdentity:
        body_kind = "form" if self.body_parameter_names else "none"
        body = (
            {name: "" for name in self.body_parameter_names}
            if self.body_parameter_names
            else None
        )
        return logical_http_action_identity(
            method=self.method,
            url=self.discovered_url,
            query={name: "" for name in self.query_parameter_names},
            body_kind=body_kind,
            body=body,
        )

    def to_dict(self) -> dict[str, Any]:
        """Report/State 직렬화를 위한 dict 변환."""
        return {
            "source_url": self.source_url,
            "discovered_url": self.discovered_url,
            "path": self.path,
            "source_type": self.source_type,
            "reason": self.reason,
            "method": self.method,
            "query_parameter_names": list(self.query_parameter_names),
            "body_parameter_names": list(self.body_parameter_names),
            "evidence_event_id": self.evidence_event_id,
            "in_scope": self.in_scope,
            "promoted_to_surface": self.promoted_to_surface,
            "surface_type": self.surface_type,
            "policy": self.policy,
            "executable": self.executable,
            "discovery_depth": self.discovery_depth,
        }


@dataclass(frozen=True)
class _OpenEndedRawCandidate:
    url: str
    source_type: str
    method: str = "GET"
    query_parameter_names: tuple[str, ...] = ()
    body_parameter_names: tuple[str, ...] = ()

    def identity_key(self) -> HttpActionIdentity:
        body_kind = "form" if self.body_parameter_names else "none"
        body = (
            {name: "" for name in self.body_parameter_names}
            if self.body_parameter_names
            else None
        )
        return logical_http_action_identity(
            method=self.method,
            url=self.url,
            query={name: "" for name in self.query_parameter_names},
            body_kind=body_kind,
            body=body,
        )

    def __iter__(self):
        yield self.url
        yield self.source_type


def _is_allowed_scheme(raw: str) -> bool:
    lowered = raw.strip().lower()
    return not lowered.startswith(DISALLOWED_LINK_SCHEMES)


def _is_fragment_only_or_empty(raw: str) -> bool:
    stripped = raw.strip()
    return stripped == "" or stripped.startswith("#")


def normalize_candidate_url(base_url: str, raw: str) -> str | None:
    """raw 후보 문자열을 base_url 기준 절대 http(s) URL로 정규화한다.

    fragment-only 링크(`#section`), 빈 문자열,
    javascript:/mailto:/data:/tel: 스킴, http/https가 아닌 결과는 모두
    None을 반환해 걸러낸다. fragment는 결과 URL에서 제거한다(동일 경로의
    `#a`/`#b`가 서로 다른 후보로 중복되지 않도록).
    """
    if _is_fragment_only_or_empty(raw) or not _is_allowed_scheme(raw):
        return None

    try:
        absolute = urljoin(base_url, raw.strip())
        parsed = urlparse(absolute)
        port = parsed.port
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https"):
        return None
    if (
        not parsed.netloc
        or parsed.hostname is None
        or parsed.username is not None
        or parsed.password is not None
    ):
        return None
    if port is not None and not 0 < port <= 65535:
        return None

    normalized = urlunparse(parsed._replace(fragment=""))
    return normalized


def _value_free_raw_candidate(
    normalized_url: str, source_type: str
) -> _OpenEndedRawCandidate:
    """후보 URL 값은 제거하고 query parameter 이름만 구조로 보존한다."""
    parsed = urlparse(normalized_url)
    query_parameter_names = tuple(
        sorted(
            {
                name
                for name, _ in parse_qsl(parsed.query, keep_blank_values=True)
                if name
            }
        )
    )
    value_free_url = urlunparse(parsed._replace(query="", fragment=""))
    return _OpenEndedRawCandidate(
        value_free_url,
        source_type,
        query_parameter_names=query_parameter_names,
    )


def _extract_html_candidate_records(
    base_url: str, body: str
) -> list[_OpenEndedRawCandidate]:
    """HTML body에서 a/link/script/img/form 후보를 추출한다."""
    discovery = parse_html_surface(body)

    results: list[_OpenEndedRawCandidate] = []
    for reference in discovery.references:
        normalized = normalize_candidate_url(base_url, reference.raw_url)
        if normalized is not None:
            results.append(
                _value_free_raw_candidate(normalized, reference.source_type)
            )
    for form in discovery.forms:
        if not form.raw_action:
            continue
        normalized = normalize_candidate_url(base_url, form.raw_action)
        if normalized is not None:
            parsed = urlparse(normalized)
            action_query_names = tuple(
                sorted(
                    {
                        name
                        for name, _ in parse_qsl(
                            parsed.query, keep_blank_values=True
                        )
                        if name
                    }
                )
            )
            control_names = tuple(
                sorted({control.name for control in form.controls if control.name})
            )
            normalized = urlunparse(parsed._replace(query="", fragment=""))
            results.append(
                _OpenEndedRawCandidate(
                    normalized,
                    "html_form",
                    form.method,
                    query_parameter_names=(
                        tuple(sorted(set(action_query_names + control_names)))
                        if form.method == "GET"
                        else action_query_names
                    ),
                    body_parameter_names=(
                        control_names if form.method == "POST" else ()
                    ),
                )
            )
    return results


def extract_html_candidates(base_url: str, body: str) -> list[tuple[str, str]]:
    """기존 tuple 반환 계약을 유지하는 HTML 후보 추출 API."""
    return [
        (candidate.url, candidate.source_type)
        for candidate in _extract_html_candidate_records(base_url, body)
    ]


def _extract_robots_candidate_records(
    base_url: str, body: str
) -> list[_OpenEndedRawCandidate]:
    results: list[_OpenEndedRawCandidate] = []

    for match in _ROBOTS_DIRECTIVE_PATTERN.finditer(body):
        raw = match.group(1).strip()
        if not raw or raw == "*":
            continue
        normalized = normalize_candidate_url(base_url, raw)
        if normalized is not None:
            results.append(_value_free_raw_candidate(normalized, "robots_path"))

    for match in _ROBOTS_SITEMAP_PATTERN.finditer(body):
        raw = match.group(1).strip()
        if not raw:
            continue
        normalized = normalize_candidate_url(base_url, raw)
        if normalized is not None:
            results.append(_value_free_raw_candidate(normalized, "robots_sitemap"))

    return results


def extract_robots_candidates(base_url: str, body: str) -> list[tuple[str, str]]:
    """robots.txt의 Allow/Disallow/Sitemap 지시자에서 후보를 추출한다."""
    return [
        (candidate.url, candidate.source_type)
        for candidate in _extract_robots_candidate_records(base_url, body)
    ]


def _extract_sitemap_candidate_records(
    base_url: str, body: str
) -> list[_OpenEndedRawCandidate]:
    results: list[_OpenEndedRawCandidate] = []
    for match in _SITEMAP_LOC_PATTERN.finditer(body):
        raw = match.group(1).strip()
        if not raw:
            continue
        normalized = normalize_candidate_url(base_url, raw)
        if normalized is not None:
            results.append(_value_free_raw_candidate(normalized, "sitemap_path"))
    return results


def extract_sitemap_candidates(base_url: str, body: str) -> list[tuple[str, str]]:
    """sitemap.xml(또는 xml 응답)의 `<loc>` 값에서 후보를 추출한다."""
    return [
        (candidate.url, candidate.source_type)
        for candidate in _extract_sitemap_candidate_records(base_url, body)
    ]


def _extract_plain_text_candidate_records(
    base_url: str, body: str
) -> list[_OpenEndedRawCandidate]:
    results: list[_OpenEndedRawCandidate] = []

    for match in _ABSOLUTE_URL_PATTERN.finditer(body):
        normalized = normalize_candidate_url(base_url, match.group(0))
        if normalized is not None:
            results.append(_value_free_raw_candidate(normalized, "text_url"))

    for match in _ABSOLUTE_PATH_PATTERN.finditer(body):
        normalized = normalize_candidate_url(base_url, match.group(1))
        if normalized is not None:
            results.append(_value_free_raw_candidate(normalized, "text_path"))

    return results


def extract_plain_text_candidates(base_url: str, body: str) -> list[tuple[str, str]]:
    """HTML/XML이 아닌 plain text 응답에서 절대 URL 또는 `/path` 후보를 추출한다."""
    return [
        (candidate.url, candidate.source_type)
        for candidate in _extract_plain_text_candidate_records(base_url, body)
    ]


def _looks_like_html(content_type: str | None, body: str) -> bool:
    if content_type and "text/html" in content_type.lower():
        return True
    stripped = body.lstrip().lower()
    return stripped.startswith(("<!doctype html", "<html"))


def _looks_like_xml(content_type: str | None, path: str, body: str) -> bool:
    if path == "/sitemap.xml":
        return True
    if content_type and "xml" in content_type.lower():
        return True
    return body.lstrip().startswith("<?xml")


def _discover_open_ended_candidate_records(
    action: Any, result: Any
) -> list[_OpenEndedRawCandidate]:
    """action/result로부터 (정규화된 URL, source_type) 후보 목록을 추출한다.

    실제 요청을 만들지 않고, State를 mutate하지 않는다. status_code가
    200~399가 아니거나 body가 비어 있으면 빈 리스트를 반환한다. 응답의
    content_type/경로를 보고 HTML/robots.txt/sitemap.xml/plain text 중
    어떤 추출 규칙을 적용할지 결정한다. 중복 URL은 첫 발견만 남기고
    제거하며, 한 응답당 `MAX_CANDIDATES_PER_RESPONSE`개로 제한한다.
    """
    if getattr(result, "error", None):
        return []

    response = getattr(result, "response", None) or {}
    status_code = response.get("status_code")
    if status_code is None or status_code not in range(200, 400):
        return []

    body = response_analysis_body(result)
    if not body:
        return []

    content_type = response.get("content_type")
    path = urlparse(action.url).path or "/"

    is_html = _looks_like_html(content_type, body)
    is_xml = _looks_like_xml(content_type, path, body)
    is_robots = path == "/robots.txt"

    raw_candidates: list[_OpenEndedRawCandidate] = []
    if is_html:
        raw_candidates.extend(_extract_html_candidate_records(action.url, body))
    if is_robots:
        raw_candidates.extend(_extract_robots_candidate_records(action.url, body))
    if is_xml:
        raw_candidates.extend(_extract_sitemap_candidate_records(action.url, body))
    if not is_html and not is_xml:
        raw_candidates.extend(_extract_plain_text_candidate_records(action.url, body))

    deduped: list[_OpenEndedRawCandidate] = []
    seen: set[HttpActionIdentity] = set()
    for candidate in raw_candidates:
        try:
            key = candidate.identity_key()
        except ValueError:
            continue
        if key in seen:
            continue
        seen.add(key)
        deduped.append(candidate)
        if len(deduped) >= MAX_CANDIDATES_PER_RESPONSE:
            break

    return deduped


def discover_open_ended_candidates(
    action: Any, result: Any
) -> list[tuple[str, str]]:
    """기존 tuple 반환 계약을 유지하는 open-ended 후보 추출 API."""
    return [
        (candidate.url, candidate.source_type)
        for candidate in _discover_open_ended_candidate_records(action, result)
    ]


def _resolve_port(parsed) -> int:
    if parsed.port is not None:
        return parsed.port
    return DEFAULT_SCHEME_PORTS.get(parsed.scheme, 0)


def build_open_ended_expansion_candidates(
    action: Any,
    result: Any,
    scope: Any,
    evidence_event_id: str | None = None,
) -> list[OpenEndedExpansionCandidate]:
    """action/result로부터 `OpenEndedExpansionCandidate` 목록을 만든다.

    scope는 `tempera.state.agent_state.Scope`(또는 동일한 `allows(host,
    protocol, port)` 인터페이스를 가진 객체)를 받는다. 이 함수는
    surface_type/policy 분류를 `tempera.policy.surface_policy`에
    위임하고, scope 안인지 여부(`in_scope`)만 직접 판단한다.

    `executable`은 "지금 당장 실행됐다"는 뜻이 아니라 "scope 안이고
    policy가 auto_readonly라 자동 실행 후보가 될 수 있다"는 정책적
    신호일 뿐이다. 실제 중복 여부(이미 시도된 URL인지)는 이 함수가
    판단하지 않는다 — 그 판단은 Planner가 실행 시점에 다시 한다.
    """
    # 순환 import를 피하기 위해 함수 내부에서 import한다
    # (surface_policy.py는 이 모듈을 import하지 않지만, 향후 결합도를
    # 낮게 유지하기 위한 관례를 따른다).
    from tempera.policy.surface_policy import (
        SURFACE_POLICY_AUTO_READONLY,
        SURFACE_POLICY_HITL_REQUIRED,
        classify_open_ended_surface_type,
        policy_for_surface_type,
    )

    raw_candidates = _discover_open_ended_candidate_records(action, result)
    candidates: list[OpenEndedExpansionCandidate] = []

    for raw_candidate in raw_candidates:
        url = raw_candidate.url
        source_type = raw_candidate.source_type
        method = raw_candidate.method
        parsed = urlparse(url)
        host = parsed.hostname or ""
        protocol = parsed.scheme
        port = _resolve_port(parsed)
        in_scope = bool(scope.allows(host, protocol, port))

        surface_type = classify_open_ended_surface_type(url)
        policy = policy_for_surface_type(surface_type)
        if method != "GET":
            policy = SURFACE_POLICY_HITL_REQUIRED
        executable = (
            method == "GET"
            and in_scope
            and policy == SURFACE_POLICY_AUTO_READONLY
        )

        source_url = web_url_without_query_values(action.url)
        reason = f"discovered via {source_type} from {source_url}"
        if not in_scope:
            reason += " (out_of_scope)"

        candidates.append(
            OpenEndedExpansionCandidate(
                source_url=source_url,
                discovered_url=url,
                path=parsed.path or "/",
                source_type=source_type,
                reason=reason,
                method=method,
                query_parameter_names=raw_candidate.query_parameter_names,
                body_parameter_names=raw_candidate.body_parameter_names,
                evidence_event_id=evidence_event_id,
                in_scope=in_scope,
                promoted_to_surface=in_scope,
                surface_type=surface_type,
                policy=policy,
                executable=executable,
            )
        )

    return candidates
