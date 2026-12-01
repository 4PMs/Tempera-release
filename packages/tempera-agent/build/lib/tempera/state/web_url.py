"""웹 URL과 논리 HTTP action identity를 위한 값 비노출 정규화 도구.

이 모듈은 요청을 실행하지 않는다. URL identity에는 query 값 대신 parameter
이름만 남기고, body/query의 논리적 모양은 SHA-256 fingerprint로 표현한다.
실제 payload 값에 대한 승인 무결성은 ``ActionProposal.http_fingerprint``가
계속 담당한다.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from collections.abc import Mapping
from typing import Any
from urllib.parse import parse_qsl, quote, urljoin, urlsplit, urlunsplit

_DEFAULT_PORTS = {"http": 80, "https": 443}
_ALLOWED_BODY_KINDS = frozenset({"none", "json", "form"})
_MAX_BODY_SHAPE_DEPTH = 16

HttpActionIdentity = tuple[str, str, str, str | None]


def format_http_action_identity(identity: HttpActionIdentity) -> str:
    """논리 HTTP identity를 값 비노출 로그/리포트 문자열로 만든다."""
    method, normalized_url, parameter_fingerprint, session_ref = identity
    session_label = session_ref if session_ref is not None else "-"
    return (
        f"HTTP {method} {safe_display_url(normalized_url)} "
        f"shape={parameter_fingerprint} session={session_label}"
    )


def safe_display_url(normalized_url: str) -> str:
    """``normalize_web_url``이 붙인 ``?parameter_names=...``를 URL 밖으로 분리한다.

    ``normalize_web_url``은 실제 query 값을 숨기기 위해 parameter 이름만 남긴
    ``?parameter_names=<name1,name2>`` 형태를 URL에 그대로 이어붙여 반환한다.
    이 문자열이 그대로 Planner 프롬프트/리포트/action history(예:
    ``attempted_actions``, ``performed_actions``)에 노출되면, 유효한 URL query
    문법처럼 보이는 탓에 LLM이 ``parameter_names``를 실제 서버가 받는 query key로
    오인해 그대로 재사용할 수 있다. 이 함수는 URL에서 그 가짜
    query를 제거하고, 공백 + 괄호로 분리된 별도 라벨로만 parameter 이름을 보여줘
    URL 문법과 섞이지 않게 한다. ``normalize_web_url``/``logical_http_action_identity``
    자체는 식별자/중복판정 용도로 바뀌지 않는다 -- 이 함수는 표시용 변환이다.
    """
    parsed = urlsplit(normalized_url)
    if not parsed.query:
        return normalized_url
    names_value = next(
        (value for key, value in parse_qsl(parsed.query, keep_blank_values=True)
         if key == "parameter_names"),
        None,
    )
    base_url = urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", parsed.fragment))
    if not names_value:
        return base_url
    return f"{base_url} (query_param_names: {names_value})"


def web_url_without_query_values(url: str, *, base_url: str | None = None) -> str:
    """정규화된 웹 URL에서 query 전체를 제거해 State 저장용 URL을 만든다."""
    normalized = normalize_web_url(url, base_url=base_url)
    parsed = urlsplit(normalized)
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", ""))


def normalize_web_url(url: str, *, base_url: str | None = None) -> str:
    """URL을 값이 노출되지 않는 안정적인 웹 identity로 정규화한다.

    상대 URL은 ``base_url``을 기준으로 해석한다. fragment와 기본 포트는
    제거하고 scheme/host는 소문자로 정규화한다. Query는 실제 값을 버리고
    정렬된 고유 parameter 이름만 ``parameter_names`` 요약으로 남긴다.
    """
    if not isinstance(url, str) or not url:
        raise ValueError("url은 비어 있지 않은 문자열이어야 합니다.")
    if base_url is None and not urlsplit(url).scheme:
        raise ValueError("상대 URL을 정규화하려면 base_url이 필요합니다.")

    if base_url is not None:
        _validated_parts(base_url, field_name="base_url")
        absolute_url = urljoin(base_url, url)
    else:
        absolute_url = url

    parsed = _validated_parts(absolute_url, field_name="url")
    scheme = parsed.scheme.lower()
    hostname = parsed.hostname
    assert hostname is not None
    normalized_host = hostname.encode("idna").decode("ascii").lower()
    if ":" in normalized_host and not normalized_host.startswith("["):
        normalized_host = f"[{normalized_host}]"

    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError("url port 형식이 올바르지 않습니다.") from exc
    netloc = normalized_host
    if port is not None and port != _DEFAULT_PORTS[scheme]:
        netloc = f"{netloc}:{port}"

    path = _normalize_path(parsed.path)
    parameter_names = sorted(
        {name for name, _ in parse_qsl(parsed.query, keep_blank_values=True)}
    )
    safe_query = ""
    if parameter_names:
        encoded_names = ",".join(quote(name, safe="") for name in parameter_names)
        safe_query = f"parameter_names={encoded_names}"

    return urlunsplit((scheme, netloc, path, safe_query, ""))


def logical_parameter_fingerprint(
    *,
    url: str,
    query: Mapping[str, Any] | None = None,
    body_kind: str = "none",
    body: Any = None,
) -> str:
    """Query/body 값이 아닌 parameter 구조만 SHA-256으로 식별한다.

    URL query와 structured query는 이름만 반영한다. JSON body는 field 경로와
    scalar 타입만, form body는 field 이름만 반영한다. 따라서 CSRF처럼 매번
    회전하는 값은 같은 논리 action으로 유지되지만 parameter/body 구조가
    달라지면 다른 fingerprint가 된다.
    """
    if body_kind not in _ALLOWED_BODY_KINDS:
        raise ValueError("body_kind는 none/json/form 중 하나여야 합니다.")
    if query is None:
        query = {}
    if not isinstance(query, Mapping) or not all(
        isinstance(name, str) and name for name in query
    ):
        raise ValueError("query는 비어 있지 않은 문자열 key의 mapping이어야 합니다.")

    parsed = _validated_parts(url, field_name="url")
    query_parameter_counts = Counter(
        name for name, _ in parse_qsl(parsed.query, keep_blank_values=True)
    )
    query_parameter_counts.update(query.keys())

    if body_kind == "none":
        if body is not None:
            raise ValueError("body_kind=none에는 body가 없어야 합니다.")
        body_shape: Any = None
    elif body_kind == "form":
        if not isinstance(body, Mapping) or not all(
            isinstance(name, str) and name for name in body
        ):
            raise ValueError("form body는 비어 있지 않은 문자열 key의 mapping이어야 합니다.")
        body_shape = {"fields": sorted(body)}
    else:
        body_shape = _json_body_shape(body, depth=0, active_container_ids=set())

    logical_shape = {
        "query": sorted(query_parameter_counts.items()),
        "body_kind": body_kind,
        "body": body_shape,
    }
    encoded = json.dumps(
        logical_shape,
        sort_keys=True,
        ensure_ascii=True,
        separators=(",", ":"),
    ).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


def logical_http_action_identity(
    *,
    method: str,
    url: str,
    query: Mapping[str, Any] | None = None,
    body_kind: str = "none",
    body: Any = None,
    session_ref: str | None = None,
) -> HttpActionIdentity:
    """값을 포함하지 않는 HTTP action 논리 identity tuple을 만든다.

    Tuple 순서는 ``(method, normalized URL, parameter/body fingerprint,
    session_ref)``이다. 실제 payload 값은 포함하지 않으므로 duplicate/workflow
    identity에 사용할 수 있고, 승인과 실행의 payload 무결성은 별도의
    ``ActionProposal.http_fingerprint``가 담당한다.
    """
    if not isinstance(method, str) or not method:
        raise ValueError("method는 비어 있지 않은 문자열이어야 합니다.")
    normalized_method = method.upper()
    if re.fullmatch(r"[A-Z]+", normalized_method) is None:
        raise ValueError("method 형식이 올바르지 않습니다.")
    if session_ref is not None and re.fullmatch(
        r"[A-Za-z0-9_-]{1,64}", session_ref
    ) is None:
        raise ValueError("session_ref 형식이 올바르지 않습니다.")

    parsed = _validated_parts(url, field_name="url")
    query_parameter_counts = Counter(
        name for name, _ in parse_qsl(parsed.query, keep_blank_values=True)
    )
    query_parameter_counts.update((query or {}).keys())
    normalized_url = web_url_without_query_values(url)
    if query_parameter_counts:
        encoded_names = ",".join(
            quote(name, safe="")
            for name in sorted(query_parameter_counts.elements())
        )
        parsed_normalized = urlsplit(normalized_url)
        normalized_url = urlunsplit(
            (
                parsed_normalized.scheme,
                parsed_normalized.netloc,
                parsed_normalized.path,
                f"parameter_names={encoded_names}",
                "",
            )
        )

    return (
        normalized_method,
        normalized_url,
        logical_parameter_fingerprint(
            url=url,
            query=query,
            body_kind=body_kind,
            body=body,
        ),
        session_ref,
    )


def _validated_parts(url: str, *, field_name: str):
    if not isinstance(url, str) or not url:
        raise ValueError(f"{field_name}은 비어 있지 않은 문자열이어야 합니다.")
    try:
        parsed = urlsplit(url)
    except ValueError as exc:
        raise ValueError(f"{field_name} 형식이 올바르지 않습니다.") from exc
    if parsed.scheme.lower() not in _DEFAULT_PORTS:
        raise ValueError(f"{field_name}은 http 또는 https URL이어야 합니다.")
    if parsed.hostname is None:
        raise ValueError(f"{field_name}에는 host가 필요합니다.")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError(f"{field_name}에는 userinfo credential을 포함할 수 없습니다.")
    try:
        _ = parsed.port
    except ValueError as exc:
        raise ValueError(f"{field_name} port 형식이 올바르지 않습니다.") from exc
    return parsed


def _normalize_path(path: str) -> str:
    if not path:
        return "/"
    input_buffer = path
    output = ""
    while input_buffer:
        if input_buffer.startswith("../"):
            input_buffer = input_buffer[3:]
        elif input_buffer.startswith("./"):
            input_buffer = input_buffer[2:]
        elif input_buffer.startswith("/./"):
            input_buffer = f"/{input_buffer[3:]}"
        elif input_buffer == "/.":
            input_buffer = "/"
        elif input_buffer.startswith("/../"):
            input_buffer = f"/{input_buffer[4:]}"
            output = output.rsplit("/", 1)[0]
        elif input_buffer == "/..":
            input_buffer = "/"
            output = output.rsplit("/", 1)[0]
        elif input_buffer in {".", ".."}:
            input_buffer = ""
        else:
            search_from = 1 if input_buffer.startswith("/") else 0
            next_slash = input_buffer.find("/", search_from)
            if next_slash == -1:
                output += input_buffer
                input_buffer = ""
            else:
                output += input_buffer[:next_slash]
                input_buffer = input_buffer[next_slash:]
    if not output.startswith("/"):
        output = f"/{output}"
    return output or "/"


def _json_body_shape(
    value: Any,
    *,
    depth: int,
    active_container_ids: set[int],
) -> Any:
    if depth > _MAX_BODY_SHAPE_DEPTH:
        raise ValueError("JSON body 구조의 최대 깊이를 초과했습니다.")
    if isinstance(value, dict):
        if not all(isinstance(key, str) and key for key in value):
            raise ValueError("JSON object key는 비어 있지 않은 문자열이어야 합니다.")
        container_id = id(value)
        if container_id in active_container_ids:
            raise ValueError("JSON body에는 순환 참조를 사용할 수 없습니다.")
        active_container_ids.add(container_id)
        try:
            return {
                "type": "object",
                "fields": {
                    key: _json_body_shape(
                        value[key],
                        depth=depth + 1,
                        active_container_ids=active_container_ids,
                    )
                    for key in sorted(value)
                },
            }
        finally:
            active_container_ids.remove(container_id)
    if isinstance(value, list):
        container_id = id(value)
        if container_id in active_container_ids:
            raise ValueError("JSON body에는 순환 참조를 사용할 수 없습니다.")
        active_container_ids.add(container_id)
        try:
            item_shapes = {
                json.dumps(
                    _json_body_shape(
                        item,
                        depth=depth + 1,
                        active_container_ids=active_container_ids,
                    ),
                    sort_keys=True,
                    separators=(",", ":"),
                )
                for item in value
            }
            return {
                "type": "array",
                "item_shapes": [json.loads(shape) for shape in sorted(item_shapes)],
            }
        finally:
            active_container_ids.remove(container_id)
    if value is None:
        return {"type": "null"}
    if isinstance(value, bool):
        return {"type": "boolean"}
    if isinstance(value, int):
        return {"type": "integer"}
    if isinstance(value, float):
        return {"type": "number"}
    if isinstance(value, str):
        return {"type": "string"}
    raise ValueError("JSON body에는 지원하지 않는 값이 있습니다.")
