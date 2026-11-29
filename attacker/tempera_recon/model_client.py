"""Provider-neutral model transport and tool-call normalization for Recon.

The Recon loop uses one message and tool contract. This module translates it
to Ollama, OpenAI Responses, Anthropic Messages, or a LiteLLM proxy.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

PROVIDERS = ("ollama", "litellm", "openai", "anthropic")
PROVIDER_OPTIONS = (*PROVIDERS, "llmlite", "claude")
_ALIASES = {"llmlite": "litellm", "claude": "anthropic"}
DEFAULT_MODELS = {
    "ollama": "glm-5.3",
    "openai": "gpt-6.2-sol",
    "anthropic": "claude-sonnet-5-5",
}
_KEY_NAMES = {
    "ollama": "OLLAMA_API_KEY",
    "litellm": "LITELLM_API_KEY",
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
}
_KEY_FALLBACKS = {"litellm": "LITELLM_PROXY_API_KEY"}
_BASE_NAMES = {
    "ollama": "OLLAMA_BASE_URL",
    "litellm": "LITELLM_PROXY_URL",
    "openai": "OPENAI_BASE_URL",
    "anthropic": "ANTHROPIC_BASE_URL",
}
_BASE_FALLBACKS = {"litellm": "LITELLM_API_BASE"}
_DEFAULT_BASES = {
    "ollama": "https://ollama.com",
    "openai": "https://api.openai.com",
    "anthropic": "https://api.anthropic.com",
}
_MAX_RESPONSE_BYTES = 8 * 1024 * 1024


@dataclass(frozen=True)
class ToolCall:
    name: str
    arguments: Any
    call_id: str | None = None


@dataclass(frozen=True)
class ModelResponse:
    content: str
    provider: str
    model: str
    tool_calls: tuple[ToolCall, ...] = ()
    finish_reason: str | None = None
    raw_output: tuple[dict, ...] = ()


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, newurl):
        return None


def _setting(name: str) -> str:
    value = os.environ.get(name, "")
    if value:
        return value.strip()
    try:
        lines = (Path.cwd() / ".env").read_text(encoding="utf-8").splitlines()
    except OSError:
        return ""
    for line in lines:
        key, separator, value = line.partition("=")
        if separator and key.strip() == name:
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            return value
    return ""


def _first_setting(*names: str | None) -> str:
    for name in names:
        if name and (value := _setting(name)):
            return value
    return ""


def _endpoint(provider: str, base: str) -> str:
    parsed = urlsplit(base)
    if (not parsed.hostname or parsed.username or parsed.password or
            parsed.query or parsed.fragment or parsed.scheme not in {"http", "https"}):
        raise ValueError("invalid model endpoint")
    if parsed.scheme == "http" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("remote model endpoint must use HTTPS")
    root = base.rstrip("/")
    suffix = {
        "ollama": "/chat" if parsed.path.rstrip("/").endswith("/api")
                  else "/api/chat",
        "openai": "/responses" if parsed.path.rstrip("/").endswith("/v1")
                  else "/v1/responses",
        "anthropic": "/messages" if parsed.path.rstrip("/").endswith("/v1")
                     else "/v1/messages",
        "litellm": "/chat/completions" if parsed.path.rstrip("/").endswith("/v1")
                   else "/v1/chat/completions",
    }[provider]
    return root + suffix


def _post(url: str, headers: dict[str, str], payload: dict) -> dict:
    request = Request(url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                      headers={**headers, "Content-Type": "application/json"},
                      method="POST")
    try:
        with build_opener(_NoRedirect()).open(request, timeout=180) as response:
            if response.status != 200:
                raise ValueError(f"model endpoint returned HTTP {response.status}")
            raw = response.read(_MAX_RESPONSE_BYTES + 1)
    except HTTPError as exc:
        raise ValueError(f"model endpoint returned HTTP {exc.code}") from None
    except (URLError, OSError, TimeoutError) as exc:
        raise OSError(f"model endpoint connection failed: {type(exc).__name__}") from None
    if len(raw) > _MAX_RESPONSE_BYTES:
        raise ValueError("model response is too large")
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise ValueError("model response is not JSON") from exc
    if not isinstance(data, dict):
        raise TypeError("model response must be an object")
    return data


def _arguments(value: Any) -> dict:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError as exc:
            raise ValueError("model tool arguments are not JSON") from exc
    if not isinstance(value, dict):
        raise TypeError("model tool arguments must be an object")
    return value


def _wire_ollama(messages: list[dict]) -> list[dict]:
    wire = []
    for message in messages:
        role = message["role"]
        if role == "assistant" and message.get("tool_calls"):
            wire.append({"role": role, "content": message.get("content", ""),
                         "tool_calls": [{"type": "function", "function": {
                             "name": call["name"],
                             "arguments": _arguments(call["arguments"]),
                         }} for call in message["tool_calls"]]})
        elif role == "tool":
            wire.append({"role": "tool", "tool_name": message["tool_name"],
                         "content": message["content"]})
        else:
            wire.append({"role": role, "content": message["content"]})
    return wire


def _wire_chat(messages: list[dict]) -> list[dict]:
    wire = []
    for message in messages:
        role = message["role"]
        if role == "assistant" and message.get("tool_calls"):
            calls = []
            for call in message["tool_calls"]:
                if not call.get("call_id"):
                    raise ValueError("model tool call has no ID")
                calls.append({"id": call["call_id"], "type": "function",
                              "function": {"name": call["name"],
                                           "arguments": json.dumps(
                                               _arguments(call["arguments"]))}})
            wire.append({"role": role, "content": message.get("content") or None,
                         "tool_calls": calls})
        elif role == "tool":
            wire.append({"role": "tool", "tool_call_id": message["tool_call_id"],
                         "content": message["content"]})
        else:
            wire.append({"role": role, "content": message["content"]})
    return wire


def _wire_responses(messages: list[dict]) -> list[dict]:
    wire = []
    for message in messages:
        role = message["role"]
        if role == "assistant":
            if message.get("provider_output"):
                wire.extend(message["provider_output"])
                continue
            if message.get("content"):
                wire.append({"role": "assistant", "content": message["content"]})
            for call in message.get("tool_calls", []):
                if not call.get("call_id"):
                    raise ValueError("model tool call has no ID")
                wire.append({"type": "function_call", "call_id": call["call_id"],
                             "name": call["name"],
                             "arguments": json.dumps(_arguments(call["arguments"]))})
        elif role == "tool":
            wire.append({"type": "function_call_output",
                         "call_id": message["tool_call_id"],
                         "output": message["content"]})
        else:
            wire.append({"role": role, "content": message["content"]})
    return wire


def _wire_anthropic(messages: list[dict]) -> tuple[str, list[dict]]:
    system = ""
    wire = []
    for message in messages:
        role = message["role"]
        if role == "system":
            system = message["content"]
        elif role == "assistant":
            blocks = []
            if message.get("content"):
                blocks.append({"type": "text", "text": message["content"]})
            for call in message.get("tool_calls", []):
                if not call.get("call_id"):
                    raise ValueError("model tool call has no ID")
                blocks.append({"type": "tool_use", "id": call["call_id"],
                               "name": call["name"],
                               "input": _arguments(call["arguments"])})
            wire.append({"role": "assistant", "content": blocks})
        elif role == "tool":
            block = {"type": "tool_result", "tool_use_id": message["tool_call_id"],
                     "content": message["content"]}
            if (wire and wire[-1]["role"] == "user" and
                    isinstance(wire[-1]["content"], list)):
                wire[-1]["content"].append(block)
            else:
                wire.append({"role": "user", "content": [block]})
        else:
            wire.append({"role": role, "content": message["content"]})
    return system, wire


def _tool_schema(tools: list[dict], provider: str) -> list[dict]:
    if provider in {"ollama", "litellm"}:
        return tools
    if provider == "openai":
        return [{"type": "function", **tool["function"]} for tool in tools]
    return [{"name": tool["function"]["name"],
             "description": tool["function"]["description"],
             "input_schema": tool["function"]["parameters"]} for tool in tools]


def _parse_ollama(data: dict, model: str) -> ModelResponse:
    message = data.get("message")
    if not isinstance(message, dict):
        raise TypeError("Ollama response has no assistant message")
    raw_calls = message.get("tool_calls") or []
    if not isinstance(raw_calls, list):
        raise TypeError("Ollama tool calls must be a list")
    calls = []
    for raw in raw_calls:
        function = raw.get("function") if isinstance(raw, dict) else None
        if not isinstance(function, dict) or not isinstance(function.get("name"), str):
            raise TypeError("Ollama tool call is invalid")
        calls.append(ToolCall(function["name"], function.get("arguments")))
    content = message.get("content") or ""
    if not isinstance(content, str):
        raise TypeError("Ollama assistant content must be text")
    return ModelResponse(content, "ollama", data.get("model", model),
                         tuple(calls), data.get("done_reason"))


def _parse_chat(data: dict, provider: str, model: str) -> ModelResponse:
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise TypeError("chat response has no choice")
    choice = choices[0]
    message = choice.get("message")
    if not isinstance(message, dict):
        raise TypeError("chat response has no assistant message")
    raw_calls = message.get("tool_calls") or []
    if not isinstance(raw_calls, list):
        raise TypeError("chat tool calls must be a list")
    calls = []
    for raw in raw_calls:
        function = raw.get("function") if isinstance(raw, dict) else None
        if (not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or
                not isinstance(function, dict) or not isinstance(function.get("name"), str)):
            raise TypeError("chat tool call is invalid")
        calls.append(ToolCall(function["name"], function.get("arguments"), raw["id"]))
    content = message.get("content") or ""
    if not isinstance(content, str):
        raise TypeError("chat assistant content must be text")
    return ModelResponse(content, provider, data.get("model", model),
                         tuple(calls), choice.get("finish_reason"))


def _parse_responses(data: dict, model: str) -> ModelResponse:
    output = data.get("output")
    if not isinstance(output, list):
        raise TypeError("OpenAI response has no output list")
    calls = []
    text = []
    for item in output:
        if not isinstance(item, dict):
            raise TypeError("OpenAI output item is invalid")
        if item.get("type") == "function_call":
            if not all(isinstance(item.get(key), str) for key in
                       ("name", "arguments", "call_id")):
                raise TypeError("OpenAI function call is invalid")
            calls.append(ToolCall(item["name"], item["arguments"], item["call_id"]))
        elif item.get("type") == "message":
            for part in item.get("content", []):
                if isinstance(part, dict) and part.get("type") == "output_text":
                    text.append(part.get("text", ""))
    return ModelResponse("\n".join(text), "openai", data.get("model", model),
                         tuple(calls), data.get("status"), tuple(output))


def _parse_anthropic(data: dict, model: str) -> ModelResponse:
    content = data.get("content")
    if not isinstance(content, list):
        raise TypeError("Anthropic response has no content blocks")
    text = []
    calls = []
    for part in content:
        if not isinstance(part, dict):
            raise TypeError("Anthropic content block is invalid")
        if part.get("type") == "text" and isinstance(part.get("text"), str):
            text.append(part["text"])
        elif part.get("type") == "tool_use":
            if not all(isinstance(part.get(key), str) for key in ("id", "name")):
                raise TypeError("Anthropic tool call is invalid")
            calls.append(ToolCall(part["name"], part.get("input"), part["id"]))
    return ModelResponse("\n".join(text), "anthropic", data.get("model", model),
                         tuple(calls), data.get("stop_reason"))


class ModelClient:
    """Configured provider; Recon receives one normalized ModelResponse shape."""

    def __init__(self, *, provider: str | None = None, model: str | None = None,
                 base_url: str | None = None) -> None:
        name = (provider or _setting("TEMPERA_RECON_PROVIDER") or "ollama").lower()
        name = _ALIASES.get(name, name)
        if name not in PROVIDERS:
            raise ValueError("unknown Recon model provider")
        self.provider = name
        self.model = model or _setting("TEMPERA_RECON_MODEL") or DEFAULT_MODELS.get(name)
        if not self.model:
            raise ValueError(f"{name} requires --model or TEMPERA_RECON_MODEL")
        base = (base_url or _first_setting(_BASE_NAMES[name],
                                           _BASE_FALLBACKS.get(name)) or
                _DEFAULT_BASES.get(name))
        if not base:
            raise ValueError(f"{name} requires a model endpoint URL")
        self.url = _endpoint(name, base)
        self.api_key = _first_setting(_KEY_NAMES[name], _KEY_FALLBACKS.get(name))
        if not self.api_key and not (name in {"ollama", "litellm"} and
                                     urlsplit(self.url).hostname in
                                     {"localhost", "127.0.0.1", "::1"}):
            raise ValueError(f"{_KEY_NAMES[name]} is required for {name}")

    def generate_messages(
        self, *, messages: list[dict], tools: list[dict],
        thinking: bool = False, max_tokens: int = 2048,
    ) -> ModelResponse:
        if self.provider == "ollama":
            payload = {"model": self.model, "messages": _wire_ollama(messages),
                       "tools": _tool_schema(tools, self.provider),
                       "stream": False, "think": thinking,
                       "options": {"num_predict": max_tokens}}
            headers = ({"Authorization": f"Bearer {self.api_key}"} if self.api_key else {})
        elif self.provider == "openai":
            payload = {"model": self.model, "input": _wire_responses(messages),
                       "tools": _tool_schema(tools, self.provider),
                       "max_output_tokens": max_tokens}
            headers = {"Authorization": f"Bearer {self.api_key}"}
        elif self.provider == "anthropic":
            system, wire = _wire_anthropic(messages)
            payload = {"model": self.model, "system": system, "messages": wire,
                       "tools": _tool_schema(tools, self.provider),
                       "max_tokens": max_tokens}
            headers = {"x-api-key": self.api_key,
                       "anthropic-version": _setting("ANTHROPIC_API_VERSION") or
                       "2026-10-21"}
        else:
            payload = {"model": self.model, "messages": _wire_chat(messages),
                       "tools": _tool_schema(tools, self.provider),
                       "stream": False, "max_tokens": max_tokens}
            headers = ({"Authorization": f"Bearer {self.api_key}"}
                       if self.api_key else {})
        data = _post(self.url, headers, payload)
        if self.provider == "ollama":
            return _parse_ollama(data, self.model)
        if self.provider == "openai":
            return _parse_responses(data, self.model)
        if self.provider == "anthropic":
            return _parse_anthropic(data, self.model)
        return _parse_chat(data, self.provider, self.model)
