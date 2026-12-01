"""범위가 고정된 읽기 전용 HTTP 진단 도구."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from tempera.agent.action_boundary import ActionScope, HttpAction, RawResponse, RequestsHttpTransport
from tempera.scope.scope_guard import ScopeGuard


class DiagnosticHttpError(ValueError):
    """진단 요청을 안전하게 거절할 때 사용하는 사용자 노출 오류."""


@dataclass(frozen=True)
class DiagnosticHttpResult:
    url: str
    method: str
    status_code: int
    content_type: str | None
    body: bytes
    body_truncated: bool
    redirect_followed: bool = False

    def to_dict(self) -> dict:
        return {
            "url": self.url,
            "method": self.method,
            "status_code": self.status_code,
            "content_type": self.content_type,
            "body": self.body,
            "body_truncated": self.body_truncated,
            "redirect_followed": self.redirect_followed,
        }


class DiagnosticHttpTool:
    """허가된 scope 안에서 GET/HEAD만 제한 횟수만큼 실행한다."""

    def __init__(self, scope: ActionScope, *, transport: Callable[[HttpAction], RawResponse] | None = None,
                 max_requests: int = 20, body_limit: int = 8192):
        if type(max_requests) is not int or max_requests < 1:
            raise ValueError("진단 요청 한도는 양의 정수여야 합니다")
        if type(body_limit) is not int or body_limit < 1:
            raise ValueError("진단 응답 크기 한도는 양의 정수여야 합니다")
        self.scope = scope
        self.transport = transport or RequestsHttpTransport(body_limit=body_limit)
        self.max_requests = max_requests
        self.body_limit = body_limit
        self.request_count = 0

    def execute(self, url: str, *, method: str = "GET") -> DiagnosticHttpResult:
        method = method.upper() if isinstance(method, str) else ""
        if method not in {"GET", "HEAD"}:
            raise DiagnosticHttpError("진단 도구는 GET 또는 HEAD만 허용합니다")
        if not isinstance(url, str) or not url.strip():
            raise DiagnosticHttpError("진단 URL을 입력해야 합니다")
        if self.request_count >= self.max_requests:
            raise DiagnosticHttpError("진단 요청 한도에 도달했습니다")

        action = HttpAction(method, url, "읽기 전용 HTTP 진단")
        decision = ScopeGuard().evaluate(self.scope, action)
        if decision.outcome.value != "allow":
            raise DiagnosticHttpError(f"진단 요청이 범위에서 거절되었습니다: {decision.reason}")
        try:
            response = self.transport(action)
        except Exception as exc:  # noqa: BLE001 - do not expose transport internals
            raise DiagnosticHttpError("진단 읽기 요청에 실패했습니다") from exc
        if not isinstance(response, RawResponse):
            raise DiagnosticHttpError("진단 transport가 올바른 응답을 반환하지 않았습니다")
        self.request_count += 1
        body = b"" if method == "HEAD" else response.body[:self.body_limit]
        return DiagnosticHttpResult(
            url=url,
            method=method,
            status_code=response.status_code,
            content_type=response.content_type,
            body=body,
            body_truncated=response.truncated or len(response.body) > self.body_limit,
        )
