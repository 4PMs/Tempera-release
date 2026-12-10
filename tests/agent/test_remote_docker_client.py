"""Unit tests for the Tool Runner HTTP client the Agent uses instead of a local
Docker socket (see remote_docker_client.py's module docstring)."""
from __future__ import annotations

import base64

import pytest

from tempera.executor.remote_docker_client import RemoteDockerClient, RemoteDockerError


class _Response:
    def __init__(self, status_code: int, payload: dict | None = None, text: str = ""):
        self.status_code = status_code
        self._payload = payload or {}
        self.text = text or ""

    def json(self):
        return self._payload


def test_exec_run_sends_bearer_token_and_decodes_output(monkeypatch):
    captured = {}

    def fake_post(url, json, headers, timeout):
        captured["url"] = url
        captured["json"] = json
        captured["headers"] = headers
        captured["timeout"] = timeout
        return _Response(200, {
            "exit_code": 0,
            "stdout_b64": base64.b64encode(b"hello").decode(),
            "stderr_b64": base64.b64encode(b"").decode(),
        })

    monkeypatch.setattr("tempera.executor.remote_docker_client.requests.post", fake_post)

    client = RemoteDockerClient("http://tool-runner:8789", "secret-token")
    container = client.containers.get("cve-agent-1")
    exit_code, (stdout, stderr) = container.exec_run(["curl", "-s", "http://target:9090/"])

    assert captured["url"] == "http://tool-runner:8789/exec"
    assert captured["headers"] == {"Authorization": "Bearer secret-token"}
    assert captured["json"] == {"container_id": "cve-agent-1", "command": ["curl", "-s", "http://target:9090/"]}
    assert exit_code == 0
    assert stdout == b"hello"
    assert stderr == b""


def test_exec_run_raises_on_non_200(monkeypatch):
    monkeypatch.setattr(
        "tempera.executor.remote_docker_client.requests.post",
        lambda *a, **k: _Response(403, {"detail": "denylisted"}),
    )
    client = RemoteDockerClient("http://tool-runner:8789", "secret-token")
    with pytest.raises(RemoteDockerError, match="denylisted"):
        client.containers.get("tempera-console-1").exec_run(["id"])


def test_exec_run_raises_on_transport_failure(monkeypatch):
    import requests

    def raise_connection_error(*a, **k):
        raise requests.ConnectionError("refused")

    monkeypatch.setattr("tempera.executor.remote_docker_client.requests.post", raise_connection_error)
    client = RemoteDockerClient("http://tool-runner:8789", "secret-token")
    with pytest.raises(RemoteDockerError, match="request failed"):
        client.containers.get("cve-agent-1").exec_run(["id"])


def test_exec_run_wraps_a_non_json_response(monkeypatch):
    class _NotJson(_Response):
        def json(self):
            raise ValueError("not json")

    monkeypatch.setattr(
        "tempera.executor.remote_docker_client.requests.post",
        lambda *a, **k: _NotJson(200),
    )
    client = RemoteDockerClient("http://tool-runner:8789", "secret-token")
    with pytest.raises(RemoteDockerError, match="non-JSON"):
        client.containers.get("cve-agent-1").exec_run(["id"])


def test_exec_run_wraps_invalid_output_encoding(monkeypatch):
    monkeypatch.setattr(
        "tempera.executor.remote_docker_client.requests.post",
        lambda *a, **k: _Response(200, {"exit_code": 0, "stdout_b64": "!!!"}),
    )
    client = RemoteDockerClient("http://tool-runner:8789", "secret-token")
    with pytest.raises(RemoteDockerError, match="invalid output encoding"):
        client.containers.get("cve-agent-1").exec_run(["id"])


def test_get_requires_container_id():
    client = RemoteDockerClient("http://tool-runner:8789", "secret-token")
    with pytest.raises(RemoteDockerError):
        client.containers.get("")


def test_constructor_requires_url_and_token():
    with pytest.raises(ValueError):
        RemoteDockerClient("", "token")
    with pytest.raises(ValueError):
        RemoteDockerClient("http://tool-runner:8789", "")
