"""Docker container 안에서 shell_command를 실행하는 범용 Executor.

호출자가 명시한 container_id만 사용하며 host shell이나 docker CLI로
fallback하지 않는다. Docker SDK는 실제 실행 시에만 지연 import한다.
"""
from __future__ import annotations

import time
import re
import shlex
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ContainerShellExecutionResult:
    """ContainerShellExecutor의 구조화된 실행 결과."""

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
        action_type: str,
        command: str,
        container_id: str,
        elapsed_ms: float,
        exit_code: int | None = None,
        stdout: str = "",
        stderr: str = "",
        error: str | None = None,
        wire_attempted: bool = False,
    ) -> ContainerShellExecutionResult:
        return cls(
            request={
                "action_id": action_id,
                "action_type": action_type,
                "command": command,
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


class DockerClientError(Exception):
    """Docker SDK client 생성/초기화를 실패한 경우."""


@dataclass(frozen=True)
class ShellExecutionAuthorization:
    """Router-issued capability for one exact shell action."""

    action_fingerprint: str
    transport_token: object


class ContainerResolveError(Exception):
    """명시된 container_id를 실행 가능한 container로 찾지 못한 경우."""


class ContainerExecutionError(Exception):
    """container 내부 명령 실행에 실패한 경우."""


def resolve_container(docker_client: Any, container_id: str) -> Any:
    """Docker SDK client에서 명시된 container_id를 조회한다."""
    if not container_id:
        raise ContainerResolveError("container_id가 비어 있습니다.")
    try:
        return docker_client.containers.get(container_id)
    except Exception as exc:  # Docker SDK 예외 타입을 하드 의존하지 않는다.
        raise ContainerResolveError(
            f"container_id {container_id!r}를 실행 가능한 container로 "
            f"resolve하지 못했습니다: {type(exc).__name__}"
        ) from exc


def execute_container_command(
        container: Any,
        command: str,
) -> tuple[int | None, Any]:
    """Container 내부에서 명령을 실행하고 SDK 오류를 로컬 오류로 변환한다."""
    try:
        return container.exec_run(command, demux=True)
    except Exception as exc:  # Docker SDK 예외 타입을 하드 의존하지 않는다.
        raise ContainerExecutionError(
            f"container.exec_run 실행 중 오류: "
            f"{type(exc).__name__}: {exc}"
        ) from exc


def _default_docker_client() -> Any:
    import os

    runner_url = (os.environ.get("TEMPERA_TOOL_RUNNER_URL") or "").strip()
    runner_token = (os.environ.get("TEMPERA_TOOL_RUNNER_TOKEN") or "").strip()
    if runner_url and runner_token:
        # The Agent process never holds the host Docker socket itself: it handles
        # LLM-shaped input end to end, so that access instead lives in the separate,
        # narrowly-scoped Tool Runner service (apps/tool-runner). See
        # remote_docker_client.py's module docstring for why.
        from tempera.executor.remote_docker_client import RemoteDockerClient

        return RemoteDockerClient(runner_url, runner_token)
    if runner_url or runner_token:
        # Half-configured is a misconfiguration, not a licence to improvise.
        # Falling through to docker.from_env() here would silently hand the
        # LLM-driven process the exact capability the Tool Runner exists to
        # withhold, so refuse instead of degrading to a more privileged path.
        missing = "TEMPERA_TOOL_RUNNER_TOKEN" if runner_url else "TEMPERA_TOOL_RUNNER_URL"
        raise DockerClientError(
            f"Tool Runner 경로가 반만 설정되었습니다. {missing}이(가) 비어 있어 실행할 수 없고, "
            "호스트 Docker 소켓으로 대체 실행하지 않습니다. 두 값을 모두 설정하세요 "
            f"(URL={runner_url or '비어 있음'}, "
            f"TOKEN={'설정됨' if runner_token else '비어 있음'})."
        )
    # Neither value is set: a non-containerized checkout that owns its docker.sock
    # and has no Tool Runner in the deployment. This is the documented local mode.
    try:
        import docker  # type: ignore
        from docker.errors import DockerException  # type: ignore
    except ImportError as exc:
        raise DockerClientError(
            "container shell 실행에는 Docker SDK for Python 패키지, 또는 "
            "TEMPERA_TOOL_RUNNER_URL/TEMPERA_TOOL_RUNNER_TOKEN 환경변수가 필요합니다."
        ) from exc
    try:
        return docker.from_env()
    except DockerException as exc:
        raise DockerClientError(
            f"Docker SDK client를 from_env()로 생성하지 못했습니다: {type(exc).__name__}"
        ) from exc


def _normalize_exec_run_output(raw_output: Any) -> tuple[str, str]:
    if isinstance(raw_output, tuple):
        stdout_bytes, stderr_bytes = raw_output
    else:
        stdout_bytes, stderr_bytes = raw_output, None

    stdout = (stdout_bytes or b"").decode("utf-8", errors="replace")
    stderr = (stderr_bytes or b"").decode("utf-8", errors="replace")
    return stdout, stderr


class ContainerShellExecutor:
    """shell_command를 명시된 Docker container 안에서만 실행한다."""

    DEFAULT_READ_ONLY_COMMANDS = frozenset({
        "cat", "find", "grep", "head", "id", "ls", "pwd", "tail", "uname", "whoami",
    })

    def __init__(self, docker_client: Any | None = None,
                 allowed_commands: set[str] | frozenset[str] | None = None) -> None:
        self._injected_docker_client = docker_client
        self.__transport_token: object | None = None
        self.allowed_commands = frozenset(allowed_commands or self.DEFAULT_READ_ONLY_COMMANDS)

    def _bind_transport_authority(self, transport_token: object) -> None:
        if self.__transport_token is not None:
            raise RuntimeError("shell transport authority is already bound")
        self.__transport_token = transport_token

    def _get_docker_client(self) -> Any:
        if self._injected_docker_client is not None:
            return self._injected_docker_client
        return _default_docker_client()

    def execute(
        self,
        action: Any,
        *,
        authorization: ShellExecutionAuthorization | None = None,
    ) -> ContainerShellExecutionResult:
        action_id = getattr(action, "action_id", None)
        action_type = (
            getattr(action, "action_type", "shell_command") or "shell_command"
        )
        command = getattr(action, "command", "")
        container_id = getattr(action, "container_id", "")
        start = time.monotonic()

        if self.__transport_token is not None and (
            authorization is None
            or authorization.transport_token is not self.__transport_token
            or authorization.action_fingerprint != action.typed_payload_digest()
        ):
            return self._error_result(
                action_id,
                action_type,
                command,
                container_id,
                "validated transport authorization required",
                start,
            )

        if action_type != "shell_command":
            return self._error_result(
                action_id,
                action_type,
                command,
                container_id,
                f"ContainerShellExecutor는 shell_command만 실행합니다 "
                f"(받은 action_type: {action_type!r}).",
                start,
            )
        if not container_id:
            return self._error_result(
                action_id,
                action_type,
                command,
                container_id,
                "container_id가 없어 실행하지 않습니다 (host fallback 없음).",
                start,
            )

        try:
            parts = shlex.split(command, posix=True)
        except ValueError:
            parts = []
        executable = parts[0].rsplit("/", 1)[-1] if parts else ""
        if (
            not parts
            or executable not in self.allowed_commands
            or re.search(r"[;&|`$()<>\n\r]", command)
        ):
            return self._error_result(
                action_id, action_type, command, container_id,
                "shell command is outside the read-only allowlist",
                start,
            )

        wire_attempted = False
        try:
            docker_client = self._get_docker_client()
            container = resolve_container(docker_client, container_id)
            wire_attempted = True
            exit_code, raw_output = execute_container_command(container, command)
        except (DockerClientError, ContainerResolveError, ContainerExecutionError) as exc:
            return self._error_result(
                action_id,
                action_type,
                command,
                container_id,
                str(exc),
                start,
                wire_attempted=wire_attempted,
            )

        stdout, stderr = _normalize_exec_run_output(raw_output)
        return ContainerShellExecutionResult.build(
            action_id=action_id,
            action_type=action_type,
            command=command,
            container_id=container_id,
            elapsed_ms=round((time.monotonic() - start) * 1000, 2),
            exit_code=exit_code,
            stdout=stdout,
            stderr=stderr,
            wire_attempted=True,
        )

    @staticmethod
    def _error_result(
        action_id: str | None,
        action_type: str,
        command: str,
        container_id: str,
        error_message: str,
        start: float,
        *,
        wire_attempted: bool = False,
    ) -> ContainerShellExecutionResult:
        return ContainerShellExecutionResult.build(
            action_id=action_id,
            action_type=action_type,
            command=command,
            container_id=container_id,
            elapsed_ms=round((time.monotonic() - start) * 1000, 2),
            error=error_message,
            wire_attempted=wire_attempted,
        )
