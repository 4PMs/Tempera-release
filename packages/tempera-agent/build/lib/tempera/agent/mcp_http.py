"""ARTEX Streamable HTTP MCP discovery and explicitly approved tool calls.

Ports mcphttp/client.go's JSON-RPC HTTP path, session handshake, JSON/SSE
responses, and tool naming. Legacy SSE and stdio transports remain separate.
"""
from __future__ import annotations

import json
import re
from urllib.parse import urlsplit

import requests

_NAME = re.compile(r"[A-Za-z0-9_-]{1,80}\Z")
_MAX_RESPONSE = 1024 * 1024


class MCPClient:
    def __init__(self, server: str, endpoint: str, *, authorization: str | None = None,
                 session: requests.Session | None = None, timeout: float = 30):
        if not isinstance(server, str) or not _NAME.fullmatch(server):
            raise ValueError("invalid MCP server name")
        parsed = urlsplit(endpoint)
        if (parsed.scheme not in ("http", "https") or not parsed.hostname
                or parsed.username is not None or parsed.fragment
                or parsed.scheme == "http" and parsed.hostname not in
                ("localhost", "127.0.0.1", "::1")):
            raise ValueError("MCP endpoint requires HTTPS or loopback HTTP")
        if authorization is not None and (not isinstance(authorization, str)
                                           or "\r" in authorization or "\n" in authorization):
            raise ValueError("invalid MCP authorization header")
        if not isinstance(timeout, (int, float)) or not 0 < timeout <= 120:
            raise ValueError("invalid MCP timeout")
        self.server = server
        self.endpoint = endpoint
        self.authorization = authorization
        self.session = session or requests.Session()
        self.session.trust_env = False
        self.timeout = timeout
        self.session_id = ""
        self.next_id = 0
        self.catalog: dict[str, dict] = {}

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json",
                   "Accept": "application/json, text/event-stream",
                   "MCP-Protocol-Version": "2025-06-18"}
        if self.authorization:
            headers["Authorization"] = self.authorization
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        return headers

    def _request(self, method: str, params: dict, *, notification: bool = False):
        if notification:
            frame = {"jsonrpc": "2.0", "method": method, "params": params}
            request_id = None
        else:
            self.next_id += 1
            request_id = self.next_id
            frame = {"jsonrpc": "2.0", "id": request_id, "method": method,
                     "params": params}
        encoded = json.dumps(frame, ensure_ascii=False, separators=(",", ":")).encode()
        if len(encoded) > 128 * 1024:
            raise ValueError("MCP request exceeds limit")
        try:
            response = self.session.post(
                self.endpoint, data=encoded, headers=self._headers(),
                timeout=self.timeout, allow_redirects=False, stream=True,
            )
            with response:
                if response.status_code not in (200, 202):
                    raise ValueError(f"MCP HTTP status {response.status_code}")
                if not self.session_id:
                    got = response.headers.get("Mcp-Session-Id", "")
                    if got:
                        if len(got) > 256 or not got.isascii() or any(ord(c) < 33 for c in got):
                            raise ValueError("invalid MCP session ID")
                        self.session_id = got
                if notification:
                    if response.status_code != 202:
                        raise ValueError("MCP notification was not accepted")
                    return None
                if response.status_code != 200:
                    raise ValueError("MCP response is empty")
                content_type = response.headers.get("Content-Type", "").split(";", 1)[0].lower()
                if content_type == "application/json":
                    chunks = []
                    size = 0
                    for chunk in response.iter_content(chunk_size=8192):
                        size += len(chunk)
                        if size > _MAX_RESPONSE:
                            raise ValueError("MCP response exceeds limit")
                        chunks.append(chunk)
                    raw = b"".join(chunks)
                    frame = json.loads(raw)
                elif content_type == "text/event-stream":
                    frame = self._sse_response(response, request_id)
                else:
                    raise ValueError("unsupported MCP response type")
        except requests.RequestException:
            raise ValueError("MCP transport failed") from None
        if (not isinstance(frame, dict) or frame.get("jsonrpc") != "2.0"
                or frame.get("id") != request_id):
            raise ValueError("MCP response ID or version mismatch")
        if "error" in frame:
            raise ValueError("MCP server returned an error")
        if "result" not in frame:
            raise ValueError("MCP response has no result")
        return frame["result"]

    @staticmethod
    def _sse_response(response, request_id: int):
        used = 0
        for line in response.iter_lines(decode_unicode=False):
            used += len(line)
            if used > _MAX_RESPONSE:
                raise ValueError("MCP event stream exceeds limit")
            if not line.startswith(b"data:"):
                continue
            value = line[5:].strip()
            if value == b"[DONE]":
                break
            frame = json.loads(value)
            if isinstance(frame, dict) and frame.get("id") == request_id:
                return frame
        raise ValueError("MCP event stream ended without a matching response")

    def initialize(self) -> None:
        result = self._request("initialize", {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "tempera", "version": "0.1"},
        })
        if not isinstance(result, dict) or not isinstance(result.get("capabilities"), dict):
            raise TypeError("MCP initialize response is invalid")
        self._request("notifications/initialized", {}, notification=True)

    def tools(self) -> list[dict]:
        result = self._request("tools/list", {})
        if not isinstance(result, dict) or not isinstance(result.get("tools"), list):
            raise TypeError("invalid MCP tool catalog")
        output = []
        catalog = {}
        for item in result["tools"]:
            if (not isinstance(item, dict) or not isinstance(item.get("name"), str)
                    or not _NAME.fullmatch(item["name"])
                    or not isinstance(item.get("description", ""), str)
                    or not isinstance(item.get("inputSchema", {"type": "object"}), dict)
                    or item["name"] in catalog):
                raise ValueError("invalid MCP tool definition")
            full = f"mcp__{self.server}__{item['name']}"
            entry = {"name": full, "description": item.get("description", "")[:2000],
                     "input_schema": item.get("inputSchema") or {"type": "object"}}
            output.append(entry)
            catalog[item["name"]] = entry
        self.catalog = catalog
        return output

    def call_tool(self, name: str, arguments: dict, *, approved: bool = False) -> dict:
        if approved is not True:
            raise ValueError("MCP 도구를 호출하려면 명시적 승인이 필요합니다")
        if not isinstance(name, str) or name not in self.catalog:
            raise ValueError("발견된 MCP 도구 목록에 없는 도구입니다")
        if not isinstance(arguments, dict):
            raise ValueError("MCP 도구 인자는 JSON 객체여야 합니다")
        result = self._request("tools/call", {"name": name, "arguments": arguments})
        if (not isinstance(result, dict) or not isinstance(result.get("content"), list)
                or type(result.get("isError", False)) is not bool):
            raise ValueError("invalid MCP tool result")
        pieces = []
        for item in result["content"]:
            if (not isinstance(item, dict) or item.get("type") != "text"
                    or not isinstance(item.get("text"), str)):
                raise ValueError("unsupported MCP content block")
            pieces.append(item["text"])
        value = "".join(pieces)
        if len(value) > 30_000:
            value = value[:30_000] + "…"
        return {"tool": f"mcp__{self.server}__{name}", "content": value,
                "is_error": result.get("isError", False)}

    def close(self) -> None:
        if not self.session_id:
            return
        headers = self._headers()
        try:
            response = self.session.delete(self.endpoint, headers=headers,
                                           timeout=min(self.timeout, 5),
                                           allow_redirects=False)
            response.close()
        except requests.RequestException:
            pass
        self.session_id = ""
