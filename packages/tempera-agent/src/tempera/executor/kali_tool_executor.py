"""Kali Linux 컨테이너 안에서 허가된 보안 도구를 실행하는 Executor.

ContainerShellExecutor와 달리 tool + args 구조로 받아, shell 메타문자 없는
인자를 Docker exec_run에 리스트로 전달한다. 허가되지 않은 도구는 wire를
시도하지 않고 error result를 반환한다.

장시간 실행 도구(metasploit/msfconsole, hydra, hashcat, nmap, ffuf 등)는
tmux persistent session을 통해 비동기로 실행하고 폴링하여 결과를 수집한다.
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
from tempera.executor.persistent_tmux import EXIT_MARKER_RE, PersistentTmuxSession
from tempera.executor.protocol import RouterAuthorizedExecutor


ALLOWED_KALI_TOOLS: frozenset[str] = frozenset({
    # Phase 1 — 정찰
    "nmap",
    "curl",
    # Phase 2 — 열거·핑거프린팅
    "ffuf",
    "nuclei",
    # Phase 3 — 공격 검증
    "sqlmap",
    "hydra",
    # Phase 4 — 고급 익스플로잇·스크립팅
    "msfconsole",
    "python3",
})

# 장시간 실행이 예상되어 tmux 세션을 통해 실행하는 도구 목록.
LONG_RUNNING_TOOLS: frozenset[str] = frozenset({
    "ffuf",
    "hydra",
    "msfconsole",
    "nmap",
    "nuclei",
    "sqlmap",
})

# tmux 폴링 기본값: 최대 대기 시간(초)과 폴링 간격(초).
_TMUX_POLL_TIMEOUT_S = 300
_TMUX_POLL_INTERVAL_S = 3
# 출력 안정화 판단을 위해 동일 출력이 연속으로 나오는 횟수.
_TMUX_STABLE_COUNT = 2

# Decepticon UntrustedOutputMiddleware 패턴: 도구 출력은 공격자 제어 가능하므로
# 반드시 태그로 감싸 LLM이 prompt injection 위험을 인식하도록 한다.
_MAX_OUTPUT_CHARS = 8192  # 8KB — LLM context 보호

_SHELL_METACHAR_RE = re.compile(r"[;&|`$()<>\n\r]")


def _wrap_untrusted(text: str, max_chars: int = _MAX_OUTPUT_CHARS) -> str:
    """도구 출력을 UNTRUSTED 태그로 감싸고 길이를 제한한다.

    Decepticon의 UntrustedOutputMiddleware와 동일한 목적:
    - LLM에게 이 출력이 공격자 제어 가능한 데이터임을 명시한다.
    - 과도하게 긴 출력이 context를 소진하지 않도록 잘라낸다.
    """
    if not text:
        return text
    if len(text) > max_chars:
        text = text[:max_chars] + f"\n[TRUNCATED: {len(text) - max_chars} chars omitted]"
    return f"<UNTRUSTED_TOOL_OUTPUT>\n{text}\n</UNTRUSTED_TOOL_OUTPUT>"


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
                "stdout": _wrap_untrusted(stdout) if stdout else stdout,
                "stderr": _wrap_untrusted(stderr) if stderr else stderr,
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

    LONG_RUNNING_TOOLS에 속하거나 use_tmux=True인 경우 PersistentTmuxSession을
    통해 비동기 실행 + 폴링으로 출력을 수집한다. 나머지 도구는 exec_run을 사용한다.
    """

    def __init__(
        self,
        docker_client: Any | None = None,
        *,
        use_tmux: bool = False,
        tmux_timeout_s: int = _TMUX_POLL_TIMEOUT_S,
    ) -> None:
        super().__init__()
        self._docker_client = docker_client
        self._use_tmux = use_tmux
        self._tmux_timeout_s = tmux_timeout_s

    def _get_docker_client(self) -> Any:
        if self._docker_client is not None:
            return self._docker_client
        return _default_docker_client()

    def _execute_via_tmux(
        self,
        *,
        action_id: str | None,
        tool: str,
        args: str,
        container_id: str,
        start: float,
        command_str: str,
    ) -> KaliToolExecutionResult:
        """tmux persistent session을 통해 도구를 실행하고 출력을 폴링한다."""

        def _err(msg: str) -> KaliToolExecutionResult:
            return KaliToolExecutionResult.build(
                action_id=action_id,
                tool=tool,
                args=args,
                container_id=container_id,
                elapsed_ms=round((time.monotonic() - start) * 1000, 2),
                error=msg,
                wire_attempted=True,
            )

        try:
            docker_client = self._get_docker_client()
            session = PersistentTmuxSession(
                docker_client,
                container_id,
                allowed_commands=ALLOWED_KALI_TOOLS,
            )
        except Exception as exc:
            return KaliToolExecutionResult.build(
                action_id=action_id,
                tool=tool,
                args=args,
                container_id=container_id,
                elapsed_ms=round((time.monotonic() - start) * 1000, 2),
                error=f"tmux session 생성 실패: {type(exc).__name__}: {exc}",
                wire_attempted=False,
            )

        try:
            session.send_tracked(command_str)
        except Exception as exc:
            session.close()
            return _err(f"tmux send 실패: {type(exc).__name__}: {exc}")

        # 출력이 안정화될 때까지 폴링한다. 안정화는 "도구가 끝났다"만 말해줄 뿐, 성공/실패는
        # send_tracked()가 뒤이어 찍은 EXIT_MARKER에서 읽는다 (exit_code를 임의로 0으로 가정하지 않는다).
        deadline = time.monotonic() + self._tmux_timeout_s
        prev_output = ""
        stable_count = 0
        final_output = ""
        timed_out = True
        while time.monotonic() < deadline:
            time.sleep(_TMUX_POLL_INTERVAL_S)
            try:
                read_result = session.read(lines=500)
                current_output = read_result.output
            except Exception as exc:
                session.close()
                return _err(f"tmux read 실패: {type(exc).__name__}: {exc}")

            if current_output == prev_output:
                stable_count += 1
                if stable_count >= _TMUX_STABLE_COUNT:
                    final_output = current_output
                    timed_out = False
                    break
            else:
                stable_count = 0
                prev_output = current_output

        session.close()

        if timed_out:
            # 도구가 제한 시간 안에 끝나지 않았다(또는 끝났는지 확인할 수 없다): 출력은 참고용으로
            # 돌려주되, 성공으로 보고하지 않는다 — exit_code=0 가정은 멈춘 스캔도 성공으로 둔갑시킨다.
            return KaliToolExecutionResult.build(
                action_id=action_id,
                tool=tool,
                args=args,
                container_id=container_id,
                elapsed_ms=round((time.monotonic() - start) * 1000, 2),
                stdout=prev_output,
                error=f"{self._tmux_timeout_s}초 안에 끝나지 않았습니다 (pane 안정화 실패)",
                wire_attempted=True,
            )

        marker_match = EXIT_MARKER_RE.search(final_output)
        exit_code = int(marker_match.group(1)) if marker_match else None
        visible_output = final_output[:marker_match.start()].rstrip("\n") if marker_match else final_output
        error = None if marker_match else "exit 상태를 확인하지 못했습니다 (EXIT_MARKER 없음)"

        return KaliToolExecutionResult.build(
            action_id=action_id,
            tool=tool,
            args=args,
            container_id=container_id,
            elapsed_ms=round((time.monotonic() - start) * 1000, 2),
            exit_code=exit_code,
            stdout=visible_output,
            stderr="",
            error=error,
            wire_attempted=True,
        )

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

        # 장시간 실행 도구는 tmux 경로를 사용한다.
        if self._use_tmux or tool in LONG_RUNNING_TOOLS:
            command_str = f"{tool} {args}".strip()
            return self._execute_via_tmux(
                action_id=action_id,
                tool=tool,
                args=args,
                container_id=container_id,
                start=start,
                command_str=command_str,
            )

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
