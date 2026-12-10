"""Tempera Tool Runner: the only component that holds the host Docker socket.

Modeled on ARTEX's `artex-runner` split (see docs/evaluation or the design note in
compose.yaml): the Agent runtime and the Console backend both handle untrusted,
LLM-shaped input (planner proposals, HTTP responses from the target). Neither of
them is where host-level Docker control should live. This service is a small,
separately deployed HTTP surface with exactly one real capability — `docker exec`
into a container the caller names — guarded by a bearer token and a denylist of
Tempera's own infrastructure containers, so a bug or a prompt-injected proposal
in the Agent can reach only the lab/attacker containers an operator already
provisioned, never this stack's own control plane.

This is not a container lifecycle manager: it does not create, start, stop or
remove containers. KaliToolExecutor/PersistentTmuxSession already resolve an
existing, operator-approved container_id (scope.allowed_container_ids, enforced
upstream by ScopeGuard); this service only relays the exec_run call for that id.
"""
from __future__ import annotations

import base64
import os
import re

import docker
from docker.errors import DockerException, NotFound
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(title="tempera-tool-runner")

_TOKEN = os.environ.get("TEMPERA_TOOL_RUNNER_TOKEN", "")
# Containers this service must never let a caller exec into, regardless of token:
# its own control plane. A name match is substring-insensitive on purpose, so a
# compose project prefix (e.g. "tempera-console-1") still matches "console".
_DENYLIST_TERMS = tuple(
    term.strip().lower()
    for term in os.environ.get(
        "TEMPERA_TOOL_RUNNER_DENYLIST",
        "tempera-console,tempera-gateway-controller,tempera-tool-runner",
    ).split(",")
    if term.strip()
)

_docker_client: docker.DockerClient | None = None


def _client() -> docker.DockerClient:
    global _docker_client
    if _docker_client is None:
        _docker_client = docker.from_env()
    return _docker_client


def _check_token(authorization: str | None) -> None:
    if not _TOKEN:
        raise HTTPException(500, "TEMPERA_TOOL_RUNNER_TOKEN is not configured on this runner")
    expected = f"Bearer {_TOKEN}"
    if not authorization or authorization != expected:
        raise HTTPException(401, "invalid or missing bearer token")


def _check_not_denied(container_id: str) -> None:
    lowered = container_id.lower()
    for term in _DENYLIST_TERMS:
        if term in lowered:
            raise HTTPException(
                403, f"{container_id!r} matches a denylisted infrastructure container ({term!r})"
            )


class ExecRequest(BaseModel):
    container_id: str = Field(min_length=1, max_length=256)
    command: list[str] = Field(min_length=1, max_length=64)


class ExecResponse(BaseModel):
    exit_code: int | None
    stdout_b64: str
    stderr_b64: str


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.post("/exec", response_model=ExecResponse)
def exec_in_container(body: ExecRequest, authorization: str | None = Header(default=None)):
    _check_token(authorization)
    _check_not_denied(body.container_id)
    if any(not isinstance(part, str) or "\x00" in part for part in body.command):
        raise HTTPException(422, "command must be a list of strings")
    try:
        container = _client().containers.get(body.container_id)
    except NotFound as exc:
        raise HTTPException(404, f"no such container: {body.container_id!r}") from exc
    except DockerException as exc:
        raise HTTPException(502, f"Docker daemon error: {type(exc).__name__}: {exc}") from exc
    try:
        exit_code, raw = container.exec_run(body.command, demux=True)
    except DockerException as exc:
        raise HTTPException(502, f"exec failed: {type(exc).__name__}: {exc}") from exc
    stdout_bytes, stderr_bytes = raw if isinstance(raw, tuple) else (raw, None)
    return ExecResponse(
        exit_code=exit_code,
        stdout_b64=base64.b64encode(stdout_bytes or b"").decode("ascii"),
        stderr_b64=base64.b64encode(stderr_bytes or b"").decode("ascii"),
    )
