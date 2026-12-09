"""Kali Linux 컨테이너 안에서 허가된 보안 도구를 실행하는 Executor.

ContainerShellExecutor와 달리 tool + args 구조로 받아, shell 메타문자 없는
인자를 Docker exec_run에 리스트로 전달한다. 허가되지 않은 도구는 wire를
시도하지 않고 error result를 반환한다.
"""
from __future__ import annotations

import re
import shlex
import time
from dataclasses import dataclass, field
from typing import Any

from tempera.executor.container_shell_executor import (
    ContainerExecutionError,
    ContainerResolveError,
    DockerClientError,
    _default_docker_client,
    _normalize_exec_run_output,
    resolve_container,
)
from tempera.executor.protocol import RouterAuthorizedExecutor


ALLOWED_KALI_TOOLS: frozenset[str] = frozenset({
    "curl",
    "ffuf",
    "gobuster",
    "nmap",
    "nikto",
    "sqlmap",
    "whatweb",
    "wpscan",
    "nuclei",
})

_SHELL_METACHAR_RE = re.compile(r"[;&|`$()<>\n\r]")


@dataclass
class KaliToolExecutionResult:
    """KaliToolExecutor의 구조화된 실행 결과."""

    request: dict[str, Any] = field(default_factory=dict)
    response: dict[str, Any] = field(default_factory=dict)
    elapsed_ms: float = 0.0
    error: str | None = None
    wire_attempted: bool = False

    @property
    def succeeded(self) -> bool:
        return self.error is None and self.response.get("exit_code") == 0

    @classmethod
    def build(
        cls,
        *,
        action_id: str | None,
        tool: str,
        args: str,
        container_id: str,
        elapsed_ms: float,
        exit_code: int | None = None,
        stdout: str = "",
        stderr: str = "",
        error: str | None = None,
        wire_attempted: bool = False,
    ) -> KaliToolExecutionResult:
        return cls(
            request={
                "action_id": action_id,
                "action_type": "kali_tool",
                "tool": tool,
                "args": args,
                "execution_target": container_id or None,
            },
            response={
                "exit_code": exit_code,
                "stdout": stdout,
                "stderr": stderr,
                "success": error is None and exit_code == 0,
            },
            elapsed_ms=elapsed_ms,
            error=error,
            wire_attempted=wire_attempted,
        )


class KaliToolExecutor(RouterAuthorizedExecutor):
    """허가된 Kali 도구를 Docker container 안에서 실행한다.

    RouterAuthorizedExecutor를 상속하므로 ExecutorRouter가 transport
    authority를 소유한다. _execute_authorized()만 구현하면 된다.
    """

    def __init__(self, docker_client: Any | None = None) -> None:
        super().__init__()
        self._docker_client = docker_client

    def _get_docker_client(self) -> Any:
        if self._docker_client is not None:
            return self._docker_client
        return _default_docker_client()

    def _execute_authorized(self, action: Any) -> KaliToolExecutionResult:
        action_id = getattr(action, "action_id", None)
        tool = getattr(action, "tool_name", "") or getattr(action, "tool", "")
        args = getattr(action, "tool_args", "") or getattr(action, "args", "")
        container_id = getattr(action, "container_id", "")
        start = time.monotonic()

        def _err(msg: str, *, wire: bool = False) -> KaliToolExecutionResult:
            return KaliToolExecutionResult.build(
                action_id=action_id,
                tool=tool,
                args=args,
                container_id=container_id,
                elapsed_ms=round((time.monotonic() - start) * 1000, 2),
                error=msg,
                wire_attempted=wire,
            )

        if tool not in ALLOWED_KALI_TOOLS:
            return _err(
                f"도구 {tool!r}은(는) 허가 목록에 없습니다. "
                f"허가된 도구: {sorted(ALLOWED_KALI_TOOLS)}"
            )

        if not container_id:
            return _err("container_id가 없어 실행하지 않습니다 (host fallback 없음).")

        if _SHELL_METACHAR_RE.search(args):
            return _err("args에 shell 메타문자가 포함되어 있어 실행하지 않습니다.")

        try:
            parsed_args = shlex.split(args, posix=True) if args.strip() else []
        except ValueError as exc:
            return _err(f"args 파싱 실패: {exc}")

        command = [tool] + parsed_args

        wire_attempted = False
        try:
            docker_client = self._get_docker_client()
            container = resolve_container(docker_client, container_id)
            wire_attempted = True
            exit_code, raw_output = container.exec_run(command, demux=True)
        except (DockerClientError, ContainerResolveError, ContainerExecutionError) as exc:
            return _err(str(exc), wire=wire_attempted)
        except Exception as exc:  # Docker SDK 예외를 하드 의존하지 않는다.
            return _err(
                f"container exec 중 오류: {type(exc).__name__}: {exc}",
                wire=wire_attempted,
            )

        stdout, stderr = _normalize_exec_run_output(raw_output)
        return KaliToolExecutionResult.build(
            action_id=action_id,
            tool=tool,
            args=args,
            container_id=container_id,
            elapsed_ms=round((time.monotonic() - start) * 1000, 2),
            exit_code=exit_code,
            stdout=stdout,
            stderr=stderr,
            wire_attempted=True,
        )
