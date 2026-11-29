"""Small, redaction-safe client for the product's execution plane.

The Windows product is a Console, not a second Coordinator.  When a
Coordinator URL is configured this client forwards lifecycle requests to it;
the Coordinator then owns Attacker Controller, Agent Runtime and Gateway
Observer credentials.  No downstream credential is accepted from the browser.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from urllib.parse import quote
from typing import Any

import httpx


class CoordinatorError(RuntimeError):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _detail(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return "coordinator request failed"
    if isinstance(body, dict):
        value = body.get("detail") or body.get("error")
        if isinstance(value, str):
            return value
    return "coordinator request failed"


class CoordinatorClient:
    def __init__(self, base_url: str, token: str = "", timeout: float = 30.0):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._token = token
        self._lock = threading.Lock()
        self._client: httpx.Client | None = None

    def _http(self) -> httpx.Client:
        with self._lock:
            if self._client is None or self._client.is_closed:
                self._client = httpx.Client(
                    limits=httpx.Limits(max_connections=32, max_keepalive_connections=16),
                )
            return self._client

    def close(self) -> None:
        with self._lock:
            if self._client is not None:
                self._client.close()

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        if extra:
            headers.update(extra)
        return headers

    def request(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> Any:
        try:
            response = self._http().request(
                method,
                f"{self.base_url}{path}",
                json=payload,
                headers=self._headers(headers),
                params=params,
                timeout=httpx.Timeout(timeout or self.timeout, connect=8.0),
            )
        except httpx.RequestError as exc:
            raise CoordinatorError(503, "coordinator unavailable") from exc
        if response.is_error:
            raise CoordinatorError(response.status_code, _detail(response))
        if not response.content:
            return {}
        try:
            value = response.json()
        except ValueError as exc:
            raise CoordinatorError(502, "coordinator returned invalid JSON") from exc
        if not isinstance(value, (dict, list)):
            raise CoordinatorError(502, "coordinator returned an invalid API response")
        return value

    def request_bytes(
        self,
        method: str,
        path: str,
        headers: dict[str, str] | None = None,
    ) -> tuple[bytes, str, int, dict[str, str]]:
        try:
            response = self._http().request(
                method,
                f"{self.base_url}{path}",
                headers=self._headers(headers),
                timeout=self.timeout,
            )
        except httpx.RequestError as exc:
            raise CoordinatorError(503, "coordinator unavailable") from exc
        if response.is_error and response.status_code != 416:
            raise CoordinatorError(response.status_code, _detail(response))
        forwarded = {
            key: response.headers[key]
            for key in ("accept-ranges", "content-range", "content-length", "etag", "last-modified")
            if key in response.headers
        }
        return response.content, response.headers.get("content-type", "application/octet-stream"), response.status_code, forwarded

    def gateway_artifact(self, run_id: str, name: str, dest: Path, expected_bytes: int):
        path = f"/api/runs/{quote(run_id, safe='')}/gateway-artifacts/{quote(name, safe='/')}"
        try:
            with self._http().stream("GET", self.base_url + path, headers=self._headers(), timeout=self.timeout) as response:
                if response.status_code != 200:
                    raise CoordinatorError(response.status_code, "gateway file unavailable")
                total = 0
                with dest.open("xb") as stream:
                    for chunk in response.iter_bytes(65536):
                        total += len(chunk)
                        if total > expected_bytes:
                            raise ValueError("gateway file exceeds manifest size")
                        stream.write(chunk)
                if total != expected_bytes:
                    raise ValueError("gateway file size mismatch")
        except httpx.RequestError as exc:
            raise CoordinatorError(503, "gateway download interrupted") from exc

    async def stream(self, path: str):
        """Yield raw SSE bytes while keeping the upstream connection open."""
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(None, connect=8.0)) as client:
                async with client.stream("GET", f"{self.base_url}{path}", headers=self._headers()) as response:
                    if response.is_error:
                        await response.aread()
                        raise CoordinatorError(response.status_code, _detail(response))
                    async for chunk in response.aiter_bytes():
                        yield chunk
        except httpx.RequestError as exc:
            raise CoordinatorError(503, "coordinator unavailable") from exc


class RemoteOrchestrator:
    """Console-facing adapter for the Coordinator lifecycle API."""

    mode = "coordinator"

    def __init__(self, client: CoordinatorClient):
        self.client = client

    def start(self, request: dict[str, Any], idempotency_key: str | None = None) -> dict[str, Any]:
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else None
        value = self.client.request("POST", "/api/runs/batch", request, headers=headers)
        return {**value, "execution_mode": self.mode, "idempotency_key": idempotency_key}

    def active_job_ids(self) -> list[str]:
        value = self.client.request("GET", "/api/runs/batch")
        return list(value.get("job_ids") or []) if isinstance(value, dict) else []

    def status(self, job_id: str) -> dict[str, Any]:
        value = self.client.request("GET", f"/api/runs/batch/{job_id}")
        return {**value, "execution_mode": self.mode} if isinstance(value, dict) else value

    def stop(self, job_id: str) -> dict[str, Any]:
        value = self.client.request("POST", f"/api/runs/batch/{job_id}/stop")
        return {**value, "execution_mode": self.mode} if isinstance(value, dict) else value

    def run_detail(self, run_id: str) -> dict[str, Any]:
        value = self.client.request("GET", f"/api/runs/{run_id}")
        return value if isinstance(value, dict) else {}

    def history(self, limit: int = 200) -> list[dict[str, Any]]:
        value = self.client.request("GET", "/api/runs/history", params={"limit": limit})
        return [item for item in (value.get("runs") or []) if isinstance(item, dict)] if isinstance(value, dict) else []

    def logs(self, run_id: str, cursor: int = 0, limit: int = 200) -> dict[str, Any]:
        value = self.client.request("GET", f"/api/runs/{run_id}/logs", params={"cursor": cursor, "limit": limit})
        return {**value, "execution_mode": self.mode} if isinstance(value, dict) else {"run_id": run_id, "records": []}

    def agent_events(self, run_id: str, cursor: int | None = None, limit: int = 200) -> Any:
        params = {"cursor": cursor, "limit": limit} if cursor is not None else None
        value = self.client.request("GET", f"/api/runs/{run_id}/agent-events", params=params)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
        return value if isinstance(value, dict) else []

    def browser_events(self, run_id: str, cursor: int | None = None, limit: int = 1000) -> Any:
        params = {"cursor": cursor, "limit": limit} if cursor is not None else None
        value = self.client.request("GET", f"/api/runs/{run_id}/browser-events", params=params)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
        return value if isinstance(value, dict) else []

    def browser_album(self, run_id: str) -> list[dict[str, Any]]:
        value = self.client.request("GET", f"/api/runs/{run_id}/album")
        return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []

    def browser_raw_album(self, run_id: str) -> list[dict[str, Any]]:
        value = self.client.request("GET", f"/api/runs/{run_id}/raw-album")
        return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []

    def browser_media(self, run_id: str, artifact: str, range_header: str | None = None) -> tuple[bytes, str, int, dict[str, str]]:
        return self.client.request_bytes(
            "GET",
            f"/api/runs/{run_id}/browser-media/{artifact}",
            headers={"Range": range_header} if range_header else None,
        )

    def evidence(self, run_id: str) -> dict[str, Any]:
        value = self.client.request("GET", f"/api/runs/{run_id}/evidence")
        return value if isinstance(value, dict) else {}

    def environment_status(self) -> dict[str, Any]:
        value = self.client.request("GET", "/api/env/status")
        return value if isinstance(value, dict) else {}

    def inventory(self) -> dict[str, Any]:
        value = self.client.request("GET", "/api/inventory")
        return value if isinstance(value, dict) else {}

    def run_summary(self, run_id: str) -> dict[str, Any]:
        detail = self.run_detail(run_id)
        return detail.get("summary") or {}

    @staticmethod
    def sse_status(run_id: str, summary: dict[str, Any], records: list[dict[str, Any]], agent: list[dict[str, Any]], browser: list[dict[str, Any]]) -> str:
        status = {
            "run_id": run_id,
            "scenario": summary.get("scenario"),
            "model": summary.get("model"),
            "state": summary.get("status") or summary.get("state"),
            "stage": summary.get("stage"),
            "step": max(len(agent), len([row for row in browser if row.get("action") != "episode_end"])),
            "max_steps": summary.get("max_steps"),
            "updated_at": summary.get("finished_at") or summary.get("started_at"),
            "last_action": (browser[-1].get("op") or browser[-1].get("action")) if browser else None,
        }
        return f"event: status\ndata: {json.dumps(status, separators=(',', ':'))}\n\n"
