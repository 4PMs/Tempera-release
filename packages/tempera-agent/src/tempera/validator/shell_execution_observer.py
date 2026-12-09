"""shell_command 실행 결과에서 관측 가능한 완료 사실을 추출한다."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

SEVERITY_INFO = "info"


@dataclass
class ShellExecutionFinding:
    """명령 실행 결과의 관측 사실 요약."""

    finding_type: str
    title: str
    severity: str
    action_id: str | None
    command: str
    container_id: str
    exit_code: int | None
    execution_completed: bool
    summary: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "finding_type": self.finding_type,
            "title": self.title,
            "severity": self.severity,
            "action_id": self.action_id,
            "command": self.command,
            "container_id": self.container_id,
            "exit_code": self.exit_code,
            "execution_completed": self.execution_completed,
            "summary": self.summary,
        }


def _extract_result_fields(execution_result: Any) -> tuple[dict[str, Any], Any]:
    if isinstance(execution_result, dict):
        return execution_result.get("response") or {}, execution_result.get("error")
    return execution_result.response or {}, execution_result.error


def observe_shell_execution(
    action: Any, execution_result: Any
) -> ShellExecutionFinding | None:
    """실제로 완료된 shell/kali_tool 실행만 정보성 finding으로 변환한다."""
    response, error = _extract_result_fields(execution_result)
    if error:
        return None

    action_type = getattr(action, "action_type", "shell_command")
    action_id = getattr(action, "action_id", None)
    container_id = getattr(action, "container_id", "")
    exit_code = response.get("exit_code")

    if action_type == "kali_tool":
        tool_name = getattr(action, "tool_name", "") or getattr(action, "tool", "")
        tool_args = getattr(action, "tool_args", "") or getattr(action, "args", "")
        command = f"{tool_name} {tool_args}".strip()
        summary = (
            f"kali_tool '{command}' (container={container_id})이 실행 "
            f"완료되었습니다 (exit_code={exit_code})."
        )
        finding_type = "kali_tool_execution_completed"
        title = "Kali Tool Execution Completed"
    else:
        command = getattr(action, "command", "")
        summary = (
            f"shell_command '{command}' (container={container_id})이 실행 "
            f"완료되었습니다 (exit_code={exit_code})."
        )
        finding_type = "shell_execution_completed"
        title = "Shell Command Execution Completed"

    return ShellExecutionFinding(
        finding_type=finding_type,
        title=title,
        severity=SEVERITY_INFO,
        action_id=action_id,
        command=command,
        container_id=container_id,
        exit_code=exit_code,
        execution_completed=True,
        summary=summary,
    )
