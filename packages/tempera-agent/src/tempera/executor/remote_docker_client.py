"""A docker-py-shaped client that talks to the Tempera Tool Runner over HTTP
instead of a local Docker socket.

KaliToolExecutor/PersistentTmuxSession/ContainerShellExecutor were written
against the small slice of the `docker` SDK they actually use:
`client.containers.get(id).exec_run(command, demux=True)`. This module
implements exactly that surface, backed by one HTTP call to the Tool Runner's
`/exec` endpoint, so none of that calling code has to change: swapping the
client a run gets (see `_default_docker_client` in container_shell_executor.py)
is enough.

Why this exists instead of `docker.from_env()` here: the Agent process handles
LLM-shaped input (planner proposals) end to end. Giving that process the host
Docker socket directly would make a single prompt-injected or buggy proposal a
path to full host control. The Tool Runner is a separate, narrowly-scoped
service that holds the socket instead (see apps/tool-runner/main.py); this is
its only client.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass
from typing import Any

import requests


class RemoteDockerError(Exception):
    """The Tool Runner could not be reached, or it refused the request."""


@dataclass
class _RemoteContainer:
    container_id: str
    runner_url: str
    token: str
    timeout_s: float

    def exec_run(self, command: list[str], demux: bool = True) -> tuple[int | None, tuple[bytes, bytes]]:
        del demux  # this client always demuxes; kept for call-site compatibility with docker-py
        try:
            response = requests.post(
                f"{self.runner_url}/exec",
                json={"container_id": self.container_id, "command": list(command)},
                headers={"Authorization": f"Bearer {self.token}"},
                timeout=self.timeout_s,
            )
        except requests.RequestException as exc:
            raise RemoteDockerError(f"tool runner request failed: {type(exc).__name__}: {exc}") from exc
        if response.status_code != 200:
            detail = _error_detail(response)
            raise RemoteDockerError(f"tool runner refused exec (HTTP {response.status_code}): {detail}")
        try:
            body = response.json()
        except ValueError as exc:
            raise RemoteDockerError("tool runner returned a non-JSON response") from exc
        if not isinstance(body, dict):
            raise RemoteDockerError("tool runner returned an invalid response body")
        try:
            stdout = base64.b64decode(body.get("stdout_b64") or "", validate=True)
            stderr = base64.b64decode(body.get("stderr_b64") or "", validate=True)
        except (TypeError, ValueError) as exc:
            raise RemoteDockerError("tool runner returned invalid output encoding") from exc
        return body.get("exit_code"), (stdout, stderr)


def _error_detail(response: Any) -> str:
    try:
        payload = response.json()
        return str(payload.get("detail", payload))
    except ValueError:
        return response.text[:200]


@dataclass
class _RemoteContainers:
    runner_url: str
    token: str
    timeout_s: float

    def get(self, container_id: str) -> _RemoteContainer:
        if not container_id:
            raise RemoteDockerError("container_id is required")
        return _RemoteContainer(container_id, self.runner_url, self.token, self.timeout_s)


class RemoteDockerClient:
    """Drop-in replacement for `docker.DockerClient` limited to `.containers.get(...).exec_run(...)`."""

    def __init__(self, runner_url: str, token: str, *, timeout_s: float = 30.0) -> None:
        if not runner_url:
            raise ValueError("runner_url is required")
        if not token:
            raise ValueError("token is required")
        self.containers = _RemoteContainers(runner_url.rstrip("/"), token, timeout_s)
