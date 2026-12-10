"""Persistent tmux session wrapper for an explicitly selected Docker container."""
from __future__ import annotations

import re
import secrets
import shlex
from dataclasses import dataclass

from tempera.executor.container_shell_executor import ContainerShellExecutor, resolve_container

# Printed into the pane right after the tracked command, by a keystroke this module sends
# itself (never built from `command` or any other caller-supplied text), so the real shell
# exit status of a long-running tool can be read back out of `tmux capture-pane` text. tmux
# has no API for a command's exit code; this is the standard way to recover one from a pane.
EXIT_MARKER = "__TEMPERA_EXIT_CODE__"
EXIT_MARKER_RE = re.compile(re.escape(EXIT_MARKER) + r":(\d+)")


@dataclass(frozen=True)
class TmuxRead:
    output: str
    exit_code: int


class PersistentTmuxSession:
    """Keeps state between commands while reusing the container shell allowlist."""

    def __init__(self, docker_client, container_id: str, *, session_name: str | None = None,
                 allowed_commands=None):
        if not container_id:
            raise ValueError("container_id is required")
        self.client = docker_client
        self.container_id = container_id
        self.name = session_name or f"tempera-{secrets.token_hex(8)}"
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", self.name):
            raise ValueError("invalid tmux session name")
        self.policy = ContainerShellExecutor(allowed_commands=allowed_commands)
        self.container = resolve_container(docker_client, container_id)
        self._exec(["tmux", "new-session", "-d", "-s", self.name])

    def _exec(self, command):
        return self.container.exec_run(command, demux=True)

    def send(self, command: str) -> None:
        self._validate(command)
        self._exec(["tmux", "send-keys", "-t", self.name, command, "Enter"])

    def send_tracked(self, command: str) -> None:
        """Like send(), and also queues a keystroke that prints the command's real exit
        status once the shell returns to its prompt. The pty's input queue holds this
        second line while the first is still running, so it always lands after it."""
        self._validate(command)
        self._exec(["tmux", "send-keys", "-t", self.name, command, "Enter"])
        # A trusted literal, never interpolated with `command` or caller input: nothing here
        # can carry shell metacharacters in from the outside.
        marker_command = f'printf "\\n{EXIT_MARKER}:%s\\n" "$?"'
        self._exec(["tmux", "send-keys", "-t", self.name, marker_command, "Enter"])

    def _validate(self, command: str) -> None:
        parts = shlex.split(command, posix=True)
        executable = parts[0].rsplit("/", 1)[-1] if parts else ""
        if not parts or executable not in self.policy.allowed_commands or re.search(r"[;&|`$()<>\n\r]", command):
            raise ValueError("shell command is outside the read-only allowlist")

    def read(self, lines: int = 200) -> TmuxRead:
        if type(lines) is not int or not 1 <= lines <= 2000:
            raise ValueError("lines must be between 1 and 2000")
        code, raw = self._exec(["tmux", "capture-pane", "-p", "-S", f"-{lines}", "-t", self.name])
        output = raw[0] if isinstance(raw, tuple) else raw
        return TmuxRead((output or b"").decode("utf-8", errors="replace"), code or 0)

    def close(self) -> None:
        self._exec(["tmux", "kill-session", "-t", self.name])
