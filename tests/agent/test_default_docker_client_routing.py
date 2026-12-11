"""`_default_docker_client()` must prefer the Tool Runner (RemoteDockerClient) when both
TEMPERA_TOOL_RUNNER_URL and TEMPERA_TOOL_RUNNER_TOKEN are set, use the local docker-py path
only when neither is set (a non-containerized checkout with real docker.sock access), and
REFUSE when only one is set. Half-configured must never fall back to the host socket: that
would silently hand the LLM-driven Agent the capability the Tool Runner exists to withhold.
This is the one seam that decides whether the Agent process or the separate Tool Runner
service ends up touching the host Docker socket."""
from __future__ import annotations

import pytest

from tempera.executor.container_shell_executor import DockerClientError, _default_docker_client
from tempera.executor.remote_docker_client import RemoteDockerClient


def _install_fake_docker(monkeypatch, calls):
    class _FakeDockerModule:
        @staticmethod
        def from_env():
            calls["from_env"] = calls.get("from_env", 0) + 1
            return "a-local-docker-client"

    monkeypatch.setitem(__import__("sys").modules, "docker", _FakeDockerModule())
    monkeypatch.setitem(__import__("sys").modules, "docker.errors", type(
        "m", (), {"DockerException": Exception}
    )())


def test_prefers_remote_client_when_runner_env_is_set(monkeypatch):
    monkeypatch.setenv("TEMPERA_TOOL_RUNNER_URL", "http://tool-runner:8789")
    monkeypatch.setenv("TEMPERA_TOOL_RUNNER_TOKEN", "secret-token")

    client = _default_docker_client()

    assert isinstance(client, RemoteDockerClient)


def test_whitespace_only_token_counts_as_missing(monkeypatch):
    monkeypatch.setenv("TEMPERA_TOOL_RUNNER_URL", "http://tool-runner:8789")
    monkeypatch.setenv("TEMPERA_TOOL_RUNNER_TOKEN", "   ")
    calls: dict[str, int] = {}
    _install_fake_docker(monkeypatch, calls)

    with pytest.raises(DockerClientError, match="TEMPERA_TOOL_RUNNER_TOKEN"):
        _default_docker_client()
    assert calls.get("from_env") is None


def test_falls_back_to_local_docker_sdk_when_runner_env_is_absent(monkeypatch):
    monkeypatch.delenv("TEMPERA_TOOL_RUNNER_URL", raising=False)
    monkeypatch.delenv("TEMPERA_TOOL_RUNNER_TOKEN", raising=False)
    import tempera.executor.container_shell_executor as module

    calls: dict[str, int] = {}
    _install_fake_docker(monkeypatch, calls)

    client = module._default_docker_client()

    assert client == "a-local-docker-client"
    assert calls.get("from_env") == 1


def test_a_half_configured_runner_refuses_instead_of_falling_back(monkeypatch):
    """A URL without a token is a misconfiguration, never a reason to use the host socket."""
    monkeypatch.setenv("TEMPERA_TOOL_RUNNER_URL", "http://tool-runner:8789")
    monkeypatch.delenv("TEMPERA_TOOL_RUNNER_TOKEN", raising=False)
    import tempera.executor.container_shell_executor as module

    calls: dict[str, int] = {}
    _install_fake_docker(monkeypatch, calls)

    with pytest.raises(DockerClientError, match="TEMPERA_TOOL_RUNNER_TOKEN"):
        module._default_docker_client()
    assert calls.get("from_env") is None, "must not reach the host Docker socket"


def test_a_token_without_a_url_also_refuses(monkeypatch):
    monkeypatch.delenv("TEMPERA_TOOL_RUNNER_URL", raising=False)
    monkeypatch.setenv("TEMPERA_TOOL_RUNNER_TOKEN", "secret-token")
    import tempera.executor.container_shell_executor as module

    calls: dict[str, int] = {}
    _install_fake_docker(monkeypatch, calls)

    with pytest.raises(DockerClientError, match="TEMPERA_TOOL_RUNNER_URL"):
        module._default_docker_client()
    assert calls.get("from_env") is None
