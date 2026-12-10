"""Regression tests for the tmux-backed long-running kali_tool path.

Before this patch, KaliToolExecutor._execute_via_tmux hardcoded exit_code=0 for every
long-running tool (nmap, ffuf, nuclei, sqlmap, hydra, msfconsole) regardless of what the
tool actually did, and reported the same fake success even when the pane never stabilized
(a hung or still-running tool). Phase-gate "coverage" and the finding-extraction pipeline
both key off exit_code==0, so every one of those tools was unconditionally treated as
having succeeded. These tests pin the fix: the real exit status is read back out of the
pane via EXIT_MARKER, and a timeout is reported as a failure, not a success.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from tempera.executor.kali_tool_executor import ALLOWED_KALI_TOOLS, KaliToolExecutor
from tempera.executor.persistent_tmux import EXIT_MARKER, PersistentTmuxSession


def _action(tool: str, args: str = "", container_id: str = "container-1") -> SimpleNamespace:
    return SimpleNamespace(action_id="a-1", tool_name=tool, tool_args=args, container_id=container_id)


class _StableContainer:
    """Simulates a tmux pane that is already stable (tool finished) by the first read,
    reporting `exit_code` as the real shell exit status via EXIT_MARKER."""

    def __init__(self, exit_code: int) -> None:
        self.sent: list[str] = []
        self._final = (
            f"root@kali:~# nmap -p 80 target\nscan output here\n"
            f"\n{EXIT_MARKER}:{exit_code}\n\nroot@kali:~# "
        ).encode()

    def exec_run(self, command, demux=True):
        if command[:2] == ["tmux", "send-keys"]:
            self.sent.append(command[4])
            return 0, (b"", b"")
        if command[:2] == ["tmux", "capture-pane"]:
            return 0, (self._final, b"")
        return 0, (b"", b"")


class _NeverStabilizesContainer:
    """Every capture-pane call returns different text: the tool never finishes."""

    def __init__(self) -> None:
        self._n = 0

    def exec_run(self, command, demux=True):
        if command[:2] == ["tmux", "capture-pane"]:
            self._n += 1
            return 0, (f"still scanning... tick {self._n}".encode(), b"")
        return 0, (b"", b"")


class _Containers:
    def __init__(self, container):
        self._container = container

    def get(self, _container_id):
        return self._container


class _Docker:
    def __init__(self, container):
        self.containers = _Containers(container)


@pytest.fixture(autouse=True)
def _no_real_sleep(monkeypatch):
    # The poll loop's own interval sleep is the only slow part of the loop; everything
    # else is in-memory, so this is the one call worth silencing for a fast test.
    monkeypatch.setattr("tempera.executor.kali_tool_executor.time.sleep", lambda _s: None)


def test_tmux_tool_reports_the_real_nonzero_exit_code_as_a_failure():
    container = _StableContainer(exit_code=1)
    executor = KaliToolExecutor(docker_client=_Docker(container))

    result = executor._execute_authorized(_action("nmap", "-p 80 target"))

    assert result.response["exit_code"] == 1
    assert result.succeeded is False
    assert result.error is None  # the tool ran; it just exited non-zero
    # The marker text itself never leaks into the reported stdout.
    assert EXIT_MARKER not in result.response["stdout"]


def test_tmux_tool_reports_a_real_success():
    container = _StableContainer(exit_code=0)
    executor = KaliToolExecutor(docker_client=_Docker(container))

    result = executor._execute_authorized(_action("nuclei", "-u http://target/"))

    assert result.response["exit_code"] == 0
    assert result.succeeded is True


def test_tmux_timeout_is_reported_as_a_failure_not_a_fake_success():
    container = _NeverStabilizesContainer()
    executor = KaliToolExecutor(docker_client=_Docker(container), tmux_timeout_s=0)

    result = executor._execute_authorized(_action("sqlmap", "-u http://target/?id=1"))

    assert result.error is not None
    assert result.succeeded is False
    assert result.response["exit_code"] is None


def test_send_tracked_queues_the_command_then_a_trusted_marker_echo():
    container = _StableContainer(exit_code=0)
    session = PersistentTmuxSession(
        _Docker(container), "container-1", session_name="test-session", allowed_commands=ALLOWED_KALI_TOOLS
    )

    session.send_tracked("nmap -p 80 target")

    assert container.sent[0] == "nmap -p 80 target"
    assert EXIT_MARKER in container.sent[1]
    assert "$?" in container.sent[1]


def test_send_tracked_still_enforces_the_allowlist_on_the_real_command():
    container = _StableContainer(exit_code=0)
    session = PersistentTmuxSession(
        _Docker(container), "container-1", session_name="test-session", allowed_commands=ALLOWED_KALI_TOOLS
    )

    with pytest.raises(ValueError):
        session.send_tracked("nmap -p 80 target; rm -rf /")
