"""Evidence를 바탕으로 read-only exposure finding을 만드는 Validator.

Oracle(정답지)은 사용하지 않는다. 이 Validator는 응답에서 관측 가능한
사실만 finding으로 남긴다. 공격 payload를 만들거나 취약점 존재를 단정하지
않으며, 새 요청을 만들지도 않는다(판단만 하고 실행하지 않는다).
"""
from __future__ import annotations

from tempera.executor.http_executor import HttpExecutionResult
from tempera.state.agent_state import ActionProposal
from tempera.state.web_url import web_url_without_query_values

REACHABLE_STATUS_RANGE = range(200, 400)
CLIENT_OR_SERVER_ERROR_RANGE = range(400, 600)


class SimpleValidator:
    """Evidence 기반으로 관측 사실 중심 Finding 목록을 만드는 단순 Validator."""

    def validate(
        self, action: ActionProposal, execution_result: HttpExecutionResult
    ) -> list[str]:
        """실행 결과를 보고 finding 목록을 만든다. 판단할 근거가 없으면 빈 리스트를 반환한다."""
        findings: list[str] = []
        safe_url = web_url_without_query_values(action.url)

        if execution_result.error:
            findings.append(f"{safe_url} 요청 중 오류 발생: {execution_result.error}")
            return findings

        response = execution_result.response or {}
        status_code = response.get("status_code")

        findings.append(self._build_status_finding(safe_url, status_code))

        if status_code == 200:
            findings.extend(self._build_well_known_path_findings(safe_url))

        server_header = self._extract_server_header(response.get("headers", {}))
        if server_header:
            findings.append(f"Server 헤더가 관측되었습니다: {server_header}")

        content_type = response.get("content_type")
        if content_type:
            findings.append(f"Content-Type이 관측되었습니다: {content_type}")

        return findings

    def _build_status_finding(self, url: str, status_code: int | None) -> str:
        """status_code 값을 보고 기본 finding 문자열 하나를 만든다."""
        if status_code is None:
            return f"{url} 응답 상태를 확인할 수 없습니다."
        if status_code in REACHABLE_STATUS_RANGE:
            return f"{url} 는 reachable 합니다 (status_code={status_code})."
        if status_code in CLIENT_OR_SERVER_ERROR_RANGE:
            return f"{url} 응답 확인됨 (status_code={status_code})."
        return f"{url} 응답 확인됨 (status_code={status_code})."

    def _build_well_known_path_findings(self, url: str) -> list[str]:
        """robots.txt / security.txt처럼 잘 알려진 경로가 200으로 존재하면 finding을 추가한다."""
        findings: list[str] = []
        if url.endswith("/robots.txt"):
            findings.append(f"robots.txt가 존재합니다: {url}")
        if url.endswith("/.well-known/security.txt"):
            findings.append(f"security.txt가 존재합니다: {url}")
        return findings

    def _extract_server_header(self, headers: dict) -> str | None:
        """Server(대소문자 무관) 헤더 값을 찾는다."""
        for key, value in headers.items():
            if key.lower() == "server":
                return value
        return None
