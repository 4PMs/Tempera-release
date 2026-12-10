"""허용된 Action만 실제로 실행하는 HTTP Executor.

Executor는 판단하지 않는다. Restraint Engine이 EXECUTE로 결정한
Action만 이 모듈로 전달되어야 한다.
"""
from __future__ import annotations

import hashlib
import json
import math
import time
import warnings
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from types import SimpleNamespace
from typing import Any
from urllib.parse import urlencode

import requests
from urllib3.exceptions import InsecureRequestWarning

from tempera.evidence.redaction import REDACTED, redact_text
from tempera.evidence.response_diff import HttpResponseSummary, normalized_body_sha256
from tempera.executor.http_session_manager import (
    HttpSessionManager,
    JsonResponseSecretExtraction,
)
from tempera.executor.request_budget import RequestBudget, RequestBudgetError
from tempera.roe_rs.core.decision_unit import JsonMember, JsonObject
from tempera.roe_rs.json.json_tree import serialize_json
from tempera.roe_rs.response_filter import ResponseFilterError, RoeRsResponseFilter
from tempera.runtime.config import DEFAULT_RESPONSE_BODY_LIMIT
from tempera.state.agent_state import ActionProposal

# 응답 본문을 Evidence에 통째로 저장하면 파일이 지나치게 커질 수 있어
# 일부만 잘라서 저장한다.
BODY_PREVIEW_LIMIT = 1000

# Expansion-aware Response Capture(프로젝트 지정 용어): Response-driven
# Surface Expansion(프로젝트 지정 용어)이 HTML 링크/robots 경로/sitemap
# loc와 bounded OpenAPI 문서를 분석할 때 참고하는 "분석 전용" body 샘플의
# 기본 길이. 이 값은
# body_preview(Evidence/State/Report에 저장되는 짧은 미리보기)와는 별개다.
# analysis_body_preview는 HttpExecutionResult에만 잠깐 담기고, Evidence
# Store/AgentState 어디에도 저장되지 않는다 (아래 HttpExecutionResult
# docstring 참고).
ANALYSIS_BODY_PREVIEW_LIMIT = 512 * 1024
RESPONSE_BODY_LIMIT = DEFAULT_RESPONSE_BODY_LIMIT
RETRYABLE_READONLY_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
RETRYABLE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
def _retry_after_seconds(headers: object) -> float | None:
    """Read Retry-After as delay seconds (delta-seconds or HTTP-date)."""
    value = None
    try:
        for key, item in dict(headers or {}).items():
            if str(key).lower() == "retry-after":
                value = str(item).strip()
                break
    except (TypeError, ValueError):
        return None
    if not value:
        return None
    try:
        seconds = float(value)
    except ValueError:
        try:
            when = parsedate_to_datetime(value)
        except (TypeError, ValueError):
            return None
        if when is None:
            return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        seconds = (when - datetime.now(timezone.utc)).total_seconds()
    if math.isnan(seconds):
        return None
    return max(0.0, seconds)


def _empty_response_info() -> dict[str, Any]:
    """요청이 아예 실패했을 때(예외 발생) 사용할 빈 response 정보."""
    return {
        "status_code": None,
        "headers": {},
        "content_type": None,
        "body_preview": "",
        "body_truncated": False,
    }


def _build_response_info(
    response: requests.Response, body_text: str, *, body_truncated: bool
) -> dict[str, Any]:
    """requests.Response로부터 Evidence에 저장할 response 정보를 만든다.

    여기서 만드는 body_preview는 기존과 동일하게 BODY_PREVIEW_LIMIT(1000자)로
    짧게 유지된다 — Expansion-aware Response Capture(프로젝트 지정 용어)가
    추가한 더 긴 분석용 샘플(analysis_body_preview)은 이 dict에 포함되지
    않고 HttpExecutionResult의 별도 필드로만 존재한다.
    """
    if 300 <= response.status_code < 400:
        location = next(
            (value for key, value in dict(response.headers).items() if key.lower() == "location"),
            None,
        )
        return {
            "status_code": response.status_code,
            "headers": {"Location": location} if location is not None else {},
            "content_type": None,
            "body_preview": "",
            "body_truncated": False,
        }

    body_preview = body_text[:BODY_PREVIEW_LIMIT]
    preview_truncated = body_truncated or len(body_text) > len(body_preview)

    # 헤더 값이 비정상적으로 크면(드문 경우) 문자열로만 남기고 잘라낸다.
    headers = {
        key: (value if len(value) <= BODY_PREVIEW_LIMIT else value[:BODY_PREVIEW_LIMIT])
        for key, value in dict(response.headers).items()
    }
    content_type = next(
        (value for key, value in headers.items() if key.lower() == "content-type"),
        None,
    )

    return {
        "status_code": response.status_code,
        "headers": headers,
        "content_type": content_type,
        "body_preview": body_preview,
        "body_truncated": preview_truncated,
    }


def _build_analysis_body_preview(body_text: str, limit: int) -> str:
    """Expansion-aware Response Capture(프로젝트 지정 용어) 전용 body 샘플.

    body_preview보다 더 긴(하지만 여전히 제한된) body 샘플을 만든다.
    이 값은 Response-driven Surface Expansion(프로젝트 지정 용어)의
    HTML/robots/sitemap 추출 단계에서만 참고용으로 쓰이며, Evidence
    Store/AgentState/Report 어디에도 저장되지 않는다 — response.text를
    한 번 더(캐시된 문자열이므로 추가 네트워크 호출 없이) 잘라서
    반환할 뿐이다.
    """
    if limit <= 0:
        return ""
    return body_text[:limit]


def _decode_body(body: bytes, encoding: str | None) -> str:
    try:
        return body.decode(encoding or "utf-8", errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


def _read_unbounded_body(response: requests.Response) -> tuple[bytes, bool, str | None]:
    iterator = getattr(response, "iter_content", None)
    if callable(iterator):
        captured = bytearray()
        try:
            for chunk in iterator(chunk_size=8192):
                if chunk:
                    captured.extend(chunk)
        except requests.RequestException as exc:
            return bytes(captured), True, str(exc)
        return bytes(captured), False, None
    try:
        content = getattr(response, "content", None)
        if isinstance(content, bytes):
            return content, False, None
        text = getattr(response, "text", "")
    except requests.RequestException as exc:
        return b"", True, str(exc)
    try:
        return str(text).encode(getattr(response, "encoding", None) or "utf-8", errors="replace"), False, None
    except LookupError:
        return str(text).encode("utf-8", errors="replace"), False, None


def _read_bounded_body(
    response: requests.Response, limit: int | None
) -> tuple[bytes, bool, str | None]:
    """Read at most limit bytes from a streamed response, plus one truncation sentinel.

    ``limit=None`` reads the whole body.
    """
    if limit is None:
        return _read_unbounded_body(response)
    iterator = getattr(response, "iter_content", None)
    if callable(iterator):
        captured = bytearray()
        try:
            for chunk in iterator(chunk_size=8192):
                if not chunk:
                    continue
                remaining = limit + 1 - len(captured)
                captured.extend(chunk[:remaining])
                if len(captured) > limit:
                    return bytes(captured[:limit]), True, None
        except requests.RequestException as exc:
            return bytes(captured[:limit]), True, str(exc)
        return bytes(captured), False, None

    try:
        content = getattr(response, "content", None)
        if isinstance(content, bytes):
            return content[:limit], len(content) > limit, None
        text = getattr(response, "text", "")
    except requests.RequestException as exc:
        return b"", True, str(exc)
    try:
        encoded = str(text).encode(
            getattr(response, "encoding", None) or "utf-8", errors="replace"
        )
    except LookupError:
        encoded = str(text).encode("utf-8", errors="replace")
    return encoded[:limit], len(encoded) > limit, None


class _TitleParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.in_title = False
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "title":
            self.in_title = True

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "title":
            self.in_title = False

    def handle_data(self, data: str) -> None:
        if self.in_title and len("".join(self.parts)) < 256:
            self.parts.append(data)


def _extract_title(body_text: str, content_type: str | None) -> str | None:
    if not content_type or "html" not in content_type.lower():
        return None
    parser = _TitleParser()
    try:
        parser.feed(body_text)
        parser.close()
    except Exception:  # noqa: BLE001 - malformed HTML has no title summary.
        return None
    title = " ".join("".join(parser.parts).split())[:256]
    return title or None


def _extract_json_keys(body: bytes, content_type: str | None) -> tuple[str, ...]:
    if not content_type or "json" not in content_type.lower():
        return ()
    try:
        parsed = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return ()
    if not isinstance(parsed, dict):
        return ()
    return tuple(sorted(str(key) for key in parsed)[:64])


def _redact_extracted_json_key(body_text: str, json_key: str) -> str:
    try:
        parsed = json.loads(
            body_text,
            object_pairs_hook=lambda pairs: JsonObject(tuple(
                JsonMember(key, value) for key, value in pairs
            )),
        )
    except json.JSONDecodeError:
        return body_text
    if not isinstance(parsed, JsonObject) or not any(
        member.key == json_key for member in parsed.members
    ):
        return body_text
    masked = JsonObject(tuple(
        JsonMember(member.key, REDACTED if member.key == json_key else member.value)
        for member in parsed.members
    ))
    return serialize_json(masked).decode("utf-8")


def _content_length(headers: dict[str, str], captured_length: int, truncated: bool) -> int | None:
    raw = next((value for key, value in headers.items() if key.lower() == "content-length"), None)
    if raw is not None:
        try:
            value = int(raw)
        except (TypeError, ValueError):
            pass
        else:
            if value >= 0:
                return value
    return None if truncated else captured_length


@dataclass
class HttpExecutionResult:
    """HTTP 요청 실행 결과.

    request는 어떤 요청을 보냈는지, response는 status_code/headers/
    content_type/body_preview/body_truncated를 담는다. elapsed_ms와 error는
    요청이 성공했든 실패했든 항상 채워진다. response는 요청 자체가 실행되지
    못한 경우(예외)에도 빈 값으로 항상 채워져 있다(None이 아니다).

    analysis_body_preview는 Expansion-aware Response Capture(프로젝트
    지정 용어)가 추가한 필드다. response["body_preview"]보다 더 긴 body
    샘플을 담을 수 있지만, response dict 안에 있지 않으므로 EvidenceStore
    (evidence JSON) / AgentState.update_from_http_result(State/final_state.json)
    / ReportWriter(report.txt) 어디에도 저장되지 않는다. 오직
    tempera.state.surface_expansion.expand_surfaces_from_http_result()가
    같은 프로세스 내에서 이 필드를 읽어 링크/경로 추출에만 사용한다.
    """

    request: dict[str, Any]
    response: dict[str, Any]
    elapsed_ms: float
    error: str | None = None
    analysis_body_preview: str = ""
    response_summary: HttpResponseSummary | None = None
    stop_reason: str | None = None
    wire_attempted: bool = True
    attempt_count: int = 1
    previous_attempts: tuple[HttpWireAttempt, ...] = ()
    blocked_before_wire: bool = False
    captured_secret_refs: dict[str, str] = field(default_factory=dict)
    roe_rs_bypass_reason: str | None = None

    @property
    def succeeded(self) -> bool:
        return self.error is None


@dataclass(frozen=True)
class HttpWireAttempt:
    action_id: str | None
    result: HttpExecutionResult


@dataclass(frozen=True)
class HttpExecutionAuthorization:
    """Router가 검증한 정확한 요청에만 부여하는 전송 capability."""

    approval_request_id: str
    request_fingerprint: str
    transport_token: object | None = None
    response_secret_extraction: JsonResponseSecretExtraction | None = None


class HttpExecutor:
    """Scope/approval 확인을 마친 요청만 전송하는 HTTP transport."""

    def __init__(
        self,
        timeout_seconds: int = 10,
        analysis_body_preview_limit: int = ANALYSIS_BODY_PREVIEW_LIMIT,
        verify_tls: bool = True,
        session_manager: HttpSessionManager | None = None,
        proxy_url: str | None = None,
        response_body_limit: int | None = RESPONSE_BODY_LIMIT,
        response_diff_ignored_json_keys: tuple[str, ...] = (),
        request_budget: RequestBudget | None = None,
        retry_action_id_factory: Callable[[], str] | None = None,
        require_post_approval: bool = True,
        response_filter: RoeRsResponseFilter | None = None,
    ):
        self.timeout_seconds = timeout_seconds
        self.analysis_body_preview_limit = analysis_body_preview_limit
        self.verify_tls = verify_tls
        self.session_manager = session_manager or HttpSessionManager(proxy_url=proxy_url)
        if response_body_limit is not None and (
            isinstance(response_body_limit, bool)
            or not isinstance(response_body_limit, int)
            or response_body_limit <= 0
        ):
            raise ValueError("response_body_limit must be a positive integer or None (unbounded)")
        if not all(isinstance(key, str) and key for key in response_diff_ignored_json_keys):
            raise ValueError("response diff ignored JSON keys must be non-empty strings")
        self.response_body_limit = response_body_limit
        self.response_diff_ignored_json_keys = tuple(response_diff_ignored_json_keys)
        self.request_budget = request_budget or RequestBudget()
        self.retry_action_id_factory = retry_action_id_factory
        self.require_post_approval = require_post_approval
        self.response_filter = response_filter
        self.__transport_token: object | None = None

    def _bind_transport_authority(self, transport_token: object) -> None:
        if self.__transport_token is not None:
            raise RuntimeError("HTTP transport authority is already bound")
        self.__transport_token = transport_token

    def close(self) -> None:
        self.session_manager.close()

    def _next_retry_action_id(
        self, base_action_id: str | None, retry_number: int
    ) -> str | None:
        if self.retry_action_id_factory is not None:
            return self.retry_action_id_factory()
        if base_action_id is None:
            return None
        return f"{base_action_id}_retry_{retry_number:04d}"

    def _capture_response_result(
        self,
        action: ActionProposal,
        response: Any,
        start_time: float,
        response_secret_extraction: JsonResponseSecretExtraction | None = None,
    ) -> HttpExecutionResult:
        if 300 <= response.status_code < 400:
            body_bytes, body_truncated, body_read_error = b"", False, None
        else:
            body_bytes, body_truncated, body_read_error = _read_bounded_body(
                response, self.response_body_limit
            )
        response_headers = dict(getattr(response, "headers", {}) or {})
        status_code = response.status_code
        filter_bypass_reason = None
        if self.response_filter is not None:
            original_body = body_bytes
            original_status = status_code
            content_type = next(
                (value for key, value in response_headers.items() if key.lower() == "content-type"),
                None,
            )
            try:
                if body_read_error is not None:
                    raise ResponseFilterError("target response could not be read")
                original_body = body_bytes
                # A filter-model timeout/unavailable response is safe to retry against the
                # already-captured body; do not resend the target request (especially POST).
                filter_error = None
                for filter_attempt in range(2):
                    try:
                        body_bytes = self.response_filter.filter(
                            body_bytes,
                            content_type,
                            truncated=body_truncated,
                            encoding=getattr(response, "encoding", None),
                        )
                        filter_error = None
                        break
                    except ResponseFilterError as exc:
                        filter_error = exc
                        if filter_attempt == 0 and exc.code in {
                            "filter_timeout", "filter_model_unavailable", "filter_invalid_model_response",
                        }:
                            continue
                        raise
                if filter_error is not None:
                    raise filter_error
                media_type = (content_type or "").partition(";")[0].strip().lower()
                filtered_content_type = (
                    "application/json"
                    if media_type in {"application/json", "text/json"} or media_type.endswith("+json")
                    else (
                        f"{media_type}; charset=utf-8"
                        if body_bytes == original_body
                        and (
                            media_type.startswith("text/")
                            or media_type in {
                                "application/xml", "application/xhtml+xml",
                                "application/javascript",
                            }
                        )
                        else "text/plain; charset=utf-8"
                    )
                )
                response_headers = {
                    "Content-Type": filtered_content_type,
                    "Content-Length": str(len(body_bytes)),
                }
                if 300 <= status_code < 400:
                    location = next(
                        (
                            value for key, value in dict(getattr(response, "headers", {}) or {}).items()
                            if key.lower() == "location"
                        ),
                        None,
                    )
                    if location is not None:
                        safe_location = self.response_filter.filter_text(
                            location, source="http_location"
                        )
                        if safe_location == location:
                            response_headers["Location"] = safe_location
                body_truncated = False
            except ResponseFilterError as exc:
                filter_bypass_reason = exc.code
                # Keep only response metadata after a filter failure.  The raw
                # body must not enter State, EvidenceStore, or any model prompt.
                body_bytes = b""
                status_code = original_status
                response_headers = {"Content-Length": "0"}
                body_truncated = False
            except Exception:  # noqa: BLE001 - filter failures fail closed.
                filter_bypass_reason = "filter_internal_error"
                body_bytes = b""
                status_code = original_status
                response_headers = {"Content-Length": "0"}
                body_truncated = False
        elapsed_ms = (time.monotonic() - start_time) * 1000
        encoding = (
            "utf-8" if self.response_filter is not None and filter_bypass_reason is None
            else getattr(response, "encoding", None) or "utf-8"
        )
        body_text = _decode_body(body_bytes, encoding)
        captured_secret_refs: dict[str, str] = {}
        extraction_error = None
        if response_secret_extraction is not None and filter_bypass_reason is None:
            try:
                if not 200 <= status_code < 300:
                    raise ValueError("auth response status is not successful")
                if body_truncated:
                    raise ValueError("auth response body was truncated")
                key, secret_ref = self.session_manager.capture_json_response_secret(
                    session_ref=action.session_ref or "",
                    response_url=str(getattr(response, "url", None) or action.url),
                    body=body_bytes,
                    profile=response_secret_extraction,
                )
                captured_secret_refs[key] = secret_ref
                body_text = _redact_extracted_json_key(body_text, key)
                body_text = redact_text(
                    body_text,
                    self.session_manager.secret_values(),
                )
            except (TypeError, ValueError) as exc:
                extraction_error = f"response secret extraction failed: {exc}"
        response_view = SimpleNamespace(status_code=status_code, headers=response_headers)
        response_info = _build_response_info(response_view, body_text, body_truncated=body_truncated)
        if action.action_id is not None:
            response_info["headers"]["X-Tempera-Action-Id"] = action.action_id
        analysis_body_preview = (
            ""
            if 300 <= status_code < 400
            else _build_analysis_body_preview(body_text, self.analysis_body_preview_limit)
        )
        content_type = response_info.get("content_type")
        summary = HttpResponseSummary(
            status_code=status_code,
            final_url=str(getattr(response, "url", None) or action.url),
            content_type=content_type,
            content_length=_content_length(
                response_headers, len(body_bytes), body_truncated
            ),
            captured_length=len(body_bytes),
            body_sha256=hashlib.sha256(body_bytes).hexdigest(),
            normalized_body_sha256=normalized_body_sha256(
                body_bytes, content_type, self.response_diff_ignored_json_keys
            ),
            body_truncated=body_truncated,
            title=_extract_title(body_text, content_type),
            json_keys=_extract_json_keys(body_bytes, content_type),
            elapsed_ms=round(elapsed_ms, 2),
        )
        close_response = getattr(response, "close", None)
        if callable(close_response):
            close_response()
        return HttpExecutionResult(
            request={
                "method": action.method.upper(),
                "url": action.url,
                "action_id": action.action_id,
            },
            response=response_info,
            elapsed_ms=round(elapsed_ms, 2),
            error=(None if filter_bypass_reason is not None else (
                f"응답 본문 읽기 실패: {body_read_error}"
                if body_read_error is not None else extraction_error
            )),
            stop_reason=None,
            analysis_body_preview=analysis_body_preview,
            response_summary=summary,
            wire_attempted=True,
            captured_secret_refs=captured_secret_refs,
            roe_rs_bypass_reason=filter_bypass_reason,
        )

    def execute(
        self,
        action: ActionProposal,
        *,
        authorization: HttpExecutionAuthorization | None = None,
    ) -> HttpExecutionResult:
        """이미 승인된 행동을 실행한다. Redirect는 항상 다음 행동으로 분리한다."""
        snapshot = ActionProposal.from_envelope(action.to_envelope())
        snapshot.action_id = action.action_id
        action = snapshot
        request_info = {
            "method": action.method.upper(),
            "url": action.url,
            "action_id": action.action_id,
        }

        try:
            action.validate()
            if self.__transport_token is not None and (
                authorization is None
                or authorization.transport_token is not self.__transport_token
                or authorization.request_fingerprint != action.http_fingerprint()
            ):
                raise ValueError("validated transport authorization required")
            if self.require_post_approval and action.method == "POST" and (
                authorization is None
                or not authorization.approval_request_id
                or authorization.request_fingerprint != action.http_fingerprint()
            ):
                raise ValueError("POST requires exact approval authorization")
            response_secret_extraction = (
                authorization.response_secret_extraction
                if authorization is not None
                else None
            )
            if response_secret_extraction is not None and (
                action.method != "POST"
                or not action.session_ref
                or not authorization.approval_request_id
            ):
                raise ValueError(
                    "response secret extraction requires an approved session-bound auth POST"
                )
            if response_secret_extraction is not None:
                response_secret_extraction.validate()
            session = self.session_manager.get(action.session_ref, url=action.url)
        except ValueError as exc:
            return HttpExecutionResult(
                request=request_info,
                response=_empty_response_info(),
                elapsed_ms=0.0,
                error=str(exc),
                wire_attempted=False,
                attempt_count=0,
            )

        start_time = time.monotonic()
        attempt_count = 0
        base_action_id = action.action_id
        previous_attempts: list[HttpWireAttempt] = []
        try:
            extra_headers = dict(action.headers)
            if action.body_kind != "none" and not any(
                key.lower() == "content-type" for key in extra_headers
            ):
                extra_headers["Content-Type"] = (
                    "application/json"
                    if action.body_kind == "json"
                    else "application/x-www-form-urlencoded"
                )
            if action.action_id is not None:
                extra_headers["X-Tempera-Action-Id"] = action.action_id
            request_options = {
                "timeout": self.timeout_seconds,
                "headers": extra_headers,
                "params": action.query or None,
                "allow_redirects": False,
                "stream": True,
            }
            if action.body_kind != "none":
                if action.body_kind == "form":
                    resolved_body = {
                        key: (
                            self.session_manager.resolve_secret(value)
                            if action._is_runtime_secret_ref(value)
                            else value
                        )
                        for key, value in action.body.items()
                    }
                    request_options["data"] = urlencode(
                        list(resolved_body.items())
                    ).encode("ascii")
                else:
                    def resolve_json_secret_refs(value: Any) -> Any:
                        if action._is_runtime_secret_ref(value):
                            return self.session_manager.resolve_secret(value)
                        if isinstance(value, dict):
                            return {
                                key: resolve_json_secret_refs(item)
                                for key, item in value.items()
                            }
                        if isinstance(value, list):
                            return [resolve_json_secret_refs(item) for item in value]
                        return value

                    request_options["data"] = json.dumps(
                        resolve_json_secret_refs(action.body),
                        ensure_ascii=False,
                        allow_nan=False,
                        separators=(",", ":"),
                    ).encode("utf-8")
            # Keep normal targets verified; local self-signed demo targets can opt out in config.
            if not self.verify_tls:
                request_options["verify"] = False
        except ValueError as exc:
            elapsed_ms = (time.monotonic() - start_time) * 1000
            return HttpExecutionResult(
                request=request_info,
                response=_empty_response_info(),
                elapsed_ms=round(elapsed_ms, 2),
                error=str(exc),
                wire_attempted=False,
                attempt_count=0,
            )
        while True:
            retry_after: float | None = None
            try:
                self.request_budget.acquire(action.url)
            except RequestBudgetError as exc:
                elapsed_ms = (time.monotonic() - start_time) * 1000
                return HttpExecutionResult(
                    request=request_info,
                    response=_empty_response_info(),
                    elapsed_ms=round(elapsed_ms, 2),
                    error=str(exc),
                    stop_reason=exc.stop_reason,
                    wire_attempted=bool(previous_attempts),
                    attempt_count=attempt_count,
                    previous_attempts=tuple(previous_attempts),
                    blocked_before_wire=True,
                )
            if attempt_count > 0:
                action.action_id = self._next_retry_action_id(
                    base_action_id, attempt_count
                )
            attempt_count += 1
            if action.action_id is not None:
                request_options["headers"]["X-Tempera-Action-Id"] = action.action_id
            try:
                if self.verify_tls:
                    response = session.request(action.method, action.url, **request_options)
                else:
                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore", InsecureRequestWarning)
                        response = session.request(action.method, action.url, **request_options)
                retry_after = _retry_after_seconds(getattr(response, "headers", None))
                attempt_result = self._capture_response_result(
                    action,
                    response,
                    start_time,
                    response_secret_extraction=response_secret_extraction,
                )
                if (
                    action.method in RETRYABLE_METHODS
                    and attempt_result.stop_reason is None
                    and attempt_result.response.get("status_code")
                    in RETRYABLE_READONLY_STATUS_CODES
                    and attempt_count <= self.request_budget.max_retries
                ):
                    attempt_result.attempt_count = attempt_count
                    previous_attempts.append(
                        HttpWireAttempt(action.action_id, attempt_result)
                    )
                    self.request_budget.sleep_before_retry(
                        attempt_count, retry_after=retry_after
                    )
                    continue
                attempt_result.attempt_count = attempt_count
                attempt_result.previous_attempts = tuple(previous_attempts)
                return attempt_result
            except requests.RequestException as exc:
                retryable = action.method in RETRYABLE_METHODS
                elapsed_ms = (time.monotonic() - start_time) * 1000
                failed_attempt = HttpExecutionResult(
                    request={**request_info, "action_id": action.action_id},
                    response=_empty_response_info(),
                    elapsed_ms=round(elapsed_ms, 2),
                    error=f"요청 실패: {exc}",
                    wire_attempted=True,
                    attempt_count=1,
                )
                if retryable and attempt_count <= self.request_budget.max_retries:
                    failed_attempt.attempt_count = attempt_count
                    previous_attempts.append(
                        HttpWireAttempt(action.action_id, failed_attempt)
                    )
                    self.request_budget.sleep_before_retry(attempt_count)
                    continue
                failed_attempt.attempt_count = attempt_count
                failed_attempt.previous_attempts = tuple(previous_attempts)
                return failed_attempt
