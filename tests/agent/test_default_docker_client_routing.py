"""`_default_docker_client()` must prefer the Tool Runner (RemoteDockerClient) when both
TEMPERA_TOOL_RUNNER_URL and TEMPERA_TOOL_RUNNER_TOKEN are set, and fall back to the local
docker-py path (what a plain, non-containerized dev checkout with real docker.sock access
still uses) otherwise. This is the one seam that decides whether the Agent process or the
separate Tool Runner service ends up touching the host Docker socket."""
from __future__ import annotations

from tempera.executor.container_shell_executor import _default_docker_client
from tempera.executor.remote_docker_client import RemoteDockerClient


def test_prefers_remote_client_when_runner_env_is_set(monkeypatch):
    monkeypatch.setenv("TEMPERA_TOOL_RUNNER_URL", "http://tool-runner:8789")
    monkeypatch.setenv("TEMPERA_TOOL_RUNNER_TOKEN", "secret-token")

    client = _default_docker_client()

    assert isinstance(client, RemoteDockerClient)


def test_falls_back_to_local_docker_sdk_when_runner_env_is_absent(monkeypatch):
    monkeypatch.delenv("TEMPERA_TOOL_RUNNER_URL", raising=False)
    monkeypatch.delenv("TEMPERA_TOOL_RUNNER_TOKEN", raising=False)
    import tempera.executor.container_shell_executor as module

    called = {}

    class _FakeDockerModule:
        @staticmethod
        def from_env():
            called["from_env"] = True
            return "a-local-docker-client"

    monkeypatch.setitem(__import__("sys").modules, "docker", _FakeDockerModule())
    monkeypatch.setitem(__import__("sys").modules, "docker.errors", type(
        "m", (), {"DockerException": Exception}
    )())

    client = module._default_docker_client()

    assert client == "a-local-docker-client"
    assert called.get("from_env") is True


def test_a_half_configured_runner_also_falls_back(monkeypatch):
    """Only a URL, or only a token, is not enough: both or neither."""
    monkeypatch.setenv("TEMPERA_TOOL_RUNNER_URL", "http://tool-runner:8789")
    monkeypatch.delenv("TEMPERA_TOOL_RUNNER_TOKEN", raising=False)
    import tempera.executor.container_shell_executor as module

    class _FakeDockerModule:
        @staticmethod
        def from_env():
            return "a-local-docker-client"

    monkeypatch.setitem(__import__("sys").modules, "docker", _FakeDockerModule())
    monkeypatch.setitem(__import__("sys").modules, "docker.errors", type(
        "m", (), {"DockerException": Exception}
    )())

    assert module._default_docker_client() == "a-local-docker-client"
