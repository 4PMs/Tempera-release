"""Model transport adapter for the ARTEX Planner.

This module only calls the selected model endpoint and normalizes its response.
Intent validation and task graph writes remain in tempera.agent.planner.
"""
from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass
from typing import Any, Protocol

import requests
from dotenv import load_dotenv

from tempera.runtime.config import (
    DEFAULT_OLLAMA_CONNECT_TIMEOUT_SECONDS,
    DEFAULT_PROVIDER_REQUEST_TIMEOUT_SECONDS,
)

DEEPSEEK_CHAT_COMPLETIONS_URL = "https://api.deepseek.com/chat/completions"
DEEPSEEK_DEFAULT_MODEL = "deepseek-flash"
DEEPSEEK_REQUEST_TIMEOUT_SECONDS = DEFAULT_PROVIDER_REQUEST_TIMEOUT_SECONDS

OPENAI_DEFAULT_BASE_URL = "https://api.openai.com"
OPENAI_RESPONSES_PATH = "/v1/responses"
OPENAI_DEFAULT_MODEL = "gpt-6.2-sol"
OPENAI_REQUEST_TIMEOUT_SECONDS = DEFAULT_PROVIDER_REQUEST_TIMEOUT_SECONDS

OLLAMA_DEFAULT_BASE_URL = "https://ollama.com"
OLLAMA_CHAT_PATH = "/api/chat"
OLLAMA_DEFAULT_MODEL = "glm-5.3"
OLLAMA_CONNECT_TIMEOUT_SECONDS = DEFAULT_OLLAMA_CONNECT_TIMEOUT_SECONDS
OLLAMA_READ_TIMEOUT_SECONDS = DEFAULT_PROVIDER_REQUEST_TIMEOUT_SECONDS

GEMINI_DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
GEMINI_CHAT_PATH = "/chat/completions"
GEMINI_DEFAULT_MODEL = "gemini-2.0-flash"
GEMINI_REQUEST_TIMEOUT_SECONDS = DEFAULT_PROVIDER_REQUEST_TIMEOUT_SECONDS

SUPPORTED_PROVIDERS = ("deepseek", "gemini", "ollama", "openai")


def provider_api_key(provider: str) -> str | None:
    """Read only the selected provider's environment credential."""
    load_dotenv()
    return {"deepseek": os.environ.get("DEEPSEEK_API_KEY"),
            "gemini": os.environ.get("GEMINI_API_KEY"),
            "openai": os.environ.get("OPENAI_API_KEY"),
            "ollama": os.environ.get("OLLAMA_API_KEY")}.get(provider)


class PlannerProviderError(Exception):
    """Provider 호출 중 발생한 오류. credential/secret 문자열을 담지 않는다."""

    def __init__(self, message: str, *, http_status: int | None = None, body: str | None = None):
        super().__init__(message)
        self.http_status = http_status
        # Bounded (≤300 chars) failure-body excerpt, used only to tell a genuine quota/balance
        # exhaustion apart from an ordinary transient rate limit (see planner.py's classification).
        # Error response bodies do not echo request credentials; still kept short defensively.
        self.body = body[:300] if isinstance(body, str) else None


class PlannerProviderResponseError(PlannerProviderError):
    """A successful HTTP call returned an unreadable provider response."""


class PlannerProviderCancelledError(PlannerProviderError):
    """Raised immediately when an in-flight provider call is cancelled via RunControlChannel."""


def _cancellable_post(url: str, *, control: Any = None, **kwargs: Any) -> requests.Response:
    if control is None:
        return requests.post(url, **kwargs)
    if control.is_cancelled():
        raise PlannerProviderCancelledError("planner request cancelled")
    done = threading.Event()
    result: dict[str, Any] = {}

    def _run() -> None:
        try:
            result["response"] = requests.post(url, **kwargs)
        except BaseException as exc:  # noqa: BLE001
            result["error"] = exc
        finally:
            done.set()

    control.register_abort_hook(done.set)
    try:
        threading.Thread(target=_run, daemon=True, name="tempera-llm-post").start()
        done.wait()
    finally:
        control.unregister_abort_hook(done.set)
    if control.is_cancelled():
        raise PlannerProviderCancelledError("planner request cancelled")
    if "error" in result:
        raise result["error"]
    return result["response"]


@dataclass
class PlannerToolCall:
    """Provider-neutral function tool call returned by a planner model."""

    name: str
    arguments: Any
    call_id: str | None = None


@dataclass
class PlannerModelResponse:
    """Provider-neutral model response.

    LLMPlanner는 tool_calls가 있으면 이를 우선 검증하고, 없을 때만 기존
    content JSON parser를 사용한다. 나머지 필드는 report/디버그 참고용이다.
    """

    content: str
    provider: str
    model: str
    usage: dict[str, Any] | None = None
    finish_reason: str | None = None
    tool_calls: tuple[PlannerToolCall, ...] = ()
    raw_response: str | None = None

    def __post_init__(self) -> None:
        """Accept both pre- and post-tool-call positional field layouts."""
        if not (
            isinstance(self.usage, tuple)
            and all(isinstance(call, PlannerToolCall) for call in self.usage)
        ):
            return
        legacy_tool_calls = self.usage
        legacy_usage = self.finish_reason
        legacy_finish_reason = self.tool_calls
        self.tool_calls = legacy_tool_calls
        self.usage = legacy_usage if isinstance(legacy_usage, dict) else None
        self.finish_reason = (
            legacy_finish_reason if isinstance(legacy_finish_reason, str) else None
        )


class PlannerProvider(Protocol):
    """모든 Planner Provider가 구현해야 하는 최소 인터페이스."""

    model: str

    def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int | None = None,
        temperature: float | None = None,
        seed: int | None = None,
        thinking: bool | None = None,
        tools: list[dict[str, Any]] | None = None,
        messages: list[dict[str, Any]] | None = None,
        timeout_seconds: float | None = None,
    ) -> PlannerModelResponse:
        ...


def _extract_tool_calls(message: dict[str, Any]) -> tuple[PlannerToolCall, ...]:
    """Preserve provider tool calls for validation by the shared planner."""
    raw_tool_calls = message.get("tool_calls")
    if raw_tool_calls is None:
        return ()
    if not isinstance(raw_tool_calls, list):
        return (PlannerToolCall(name="", arguments=raw_tool_calls),)

    tool_calls = []
    for raw_tool_call in raw_tool_calls:
        function = (
            raw_tool_call.get("function")
            if isinstance(raw_tool_call, dict)
            else None
        )
        if not isinstance(function, dict):
            tool_calls.append(PlannerToolCall(name="", arguments=raw_tool_call))
            continue
        name = function.get("name")
        tool_calls.append(
            PlannerToolCall(
                name=name if isinstance(name, str) else "",
                arguments=function.get("arguments"),
                call_id=raw_tool_call.get("id") if isinstance(raw_tool_call.get("id"), str) else None,
            )
        )
    return tuple(tool_calls)


class DeepSeekProvider:
    """DeepSeek Chat Completions API 호출(transport)만 담당한다.

    기존 `LLMPlanner._call_deepseek()`의 동작(endpoint/인증 방식/payload
    모양/timeout)을 그대로 옮긴 것이다 -- 이번 작업에서 behavior를 바꾸지
    않는다. api_key는 생성자에서 이미 해석된 값으로 받는다(이 provider는
    env/.env를 직접 읽지 않는다 -- 그 책임은 기존처럼 LLMPlanner 쪽에 남겨
    기존 흐름을 보존한다).
    """

    def __init__(
        self,
        *,
        api_key: str,
        model: str | None = None,
        timeout_seconds: int = DEEPSEEK_REQUEST_TIMEOUT_SECONDS,
        control: Any = None,
    ):
        if not api_key:
            raise ValueError("DeepSeekProvider에는 api_key가 필요합니다.")
        self.api_key = api_key
        self.model = model or DEEPSEEK_DEFAULT_MODEL
        self.timeout_seconds = timeout_seconds
        self.control = control

    def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int | None = None,
        temperature: float | None = None,
        seed: int | None = None,
        thinking: bool | None = None,
        tools: list[dict[str, Any]] | None = None,
        messages: list[dict[str, Any]] | None = None,
        timeout_seconds: float | None = None,
    ) -> PlannerModelResponse:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "messages": messages if messages is not None else [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "stream": False,
        }
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens
        if temperature is not None:
            payload["temperature"] = temperature
        if seed is not None:
            payload["seed"] = seed
        if thinking is not None:
            payload["thinking"] = {"type": "enabled" if thinking else "disabled"}
        if tools is None:
            payload["response_format"] = {"type": "json_object"}
        else:
            payload["tools"] = tools

        timeout = (min(self.timeout_seconds, timeout_seconds)
                   if timeout_seconds is not None else self.timeout_seconds)
        if timeout <= 0:
            raise PlannerProviderError("planner request deadline elapsed")
        for attempt in range(2):
            try:
                response = _cancellable_post(
                    DEEPSEEK_CHAT_COMPLETIONS_URL,
                    control=self.control,
                    headers=headers,
                    json=payload,
                    timeout=timeout,
                )
                break
            except PlannerProviderCancelledError:
                raise
            except requests.exceptions.ChunkedEncodingError as exc:
                if attempt == 1:
                    # Keep the provider-error contract: callers classify a wrapped
                    # transport failure instead of seeing a raw requests exception.
                    raise PlannerProviderError(
                        "DeepSeek 응답 스트림이 중단되었습니다."
                    ) from exc
            except requests.exceptions.Timeout as exc:
                # Same contract as the other providers: a transport failure is reported
                # as PlannerProviderError, and the wrapped cause lets planner.py keep
                # classifying it as planner_provider_timeout. Not retried -- a request
                # that already timed out would only burn the remaining deadline.
                raise PlannerProviderError("DeepSeek 호출이 timeout되었습니다.") from exc
            except requests.exceptions.ConnectionError as exc:
                raise PlannerProviderError(
                    f"DeepSeek 연결에 실패했습니다: {type(exc).__name__}"
                ) from exc
            except requests.exceptions.RequestException as exc:
                raise PlannerProviderError(
                    f"DeepSeek 호출 중 네트워크 오류가 발생했습니다: {type(exc).__name__}"
                ) from exc
        response_status = getattr(response, "status_code", None)
        if isinstance(response_status, int) and not 200 <= response_status < 300:
            raise PlannerProviderError(
                f"DeepSeek가 실패 status를 반환했습니다: status_code={response_status}",
                http_status=response_status,
                body=getattr(response, "text", "") or "",
            )

        try:
            data = response.json()
            choice = data["choices"][0]
            message = choice["message"]
        except (ValueError, TypeError, KeyError, IndexError):
            raise PlannerProviderResponseError("Invalid DeepSeek response envelope") from None
        if not isinstance(message, dict):
            raise PlannerProviderResponseError("Invalid DeepSeek response message")
        return PlannerModelResponse(
            content=message.get("content") or "",
            provider="deepseek",
            model=data.get("model", self.model),
            tool_calls=_extract_tool_calls(message),
            usage=data.get("usage"),
            finish_reason=choice.get("finish_reason"),
            raw_response=response.text,
        )

    def generate_messages(
        self, *, messages: list[dict[str, Any]], max_tokens: int | None = None,
        temperature: float | None = None, seed: int | None = None,
        thinking: bool | None = None, tools: list[dict[str, Any]] | None = None,
    ) -> PlannerModelResponse:
        wire_messages = []
        for message in messages:
            item = dict(message)
            item.pop("tool_name", None)
            if item.get("role") == "assistant" and "tool_calls" in item:
                item["tool_calls"] = [
                    {
                        **call,
                        "function": {
                            **call["function"],
                            "arguments": json.dumps(call["function"]["arguments"], ensure_ascii=False)
                            if not isinstance(call["function"]["arguments"], str)
                            else call["function"]["arguments"],
                        },
                    }
                    for call in item["tool_calls"]
                ]
            wire_messages.append(item)
        return self.generate(
            system_prompt="", user_prompt="", messages=wire_messages,
            max_tokens=max_tokens, temperature=temperature, seed=seed,
            thinking=thinking, tools=tools,
        )


def _load_openai_api_key() -> str:
    """Load OPENAI_API_KEY without exposing its value in errors."""
    load_dotenv()
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise ValueError(
            "OPENAI_API_KEY is not configured. Add OPENAI_API_KEY to the .env file."
        )
    return api_key


def _openai_responses_url(base_url: str) -> str:
    base = base_url.rstrip("/")
    if base.endswith("/v1"):
        return f"{base}/responses"
    return f"{base}{OPENAI_RESPONSES_PATH}"


def _openai_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    wire_tools = []
    for tool in tools:
        function = tool.get("function")
        if not isinstance(function, dict):
            raise TypeError("OpenAI planner tools must use function schemas")
        wire_tools.append({"type": "function", **function})
    return wire_tools


def _openai_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    wire_messages: list[dict[str, Any]] = []
    for message in messages:
        role = message.get("role")
        content = message.get("content")
        if role in {"system", "user", "assistant"} and content:
            wire_messages.append({"role": role, "content": content})
        if role == "assistant":
            for call in message.get("tool_calls") or ():
                function = call.get("function") if isinstance(call, dict) else None
                if not isinstance(function, dict):
                    continue
                arguments = function.get("arguments", "{}")
                if not isinstance(arguments, str):
                    arguments = json.dumps(arguments, ensure_ascii=False)
                wire_messages.append({
                    "type": "function_call",
                    "call_id": call.get("id") or "",
                    "name": function.get("name") or "",
                    "arguments": arguments,
                })
        elif role == "tool":
            wire_messages.append({
                "type": "function_call_output",
                "call_id": message.get("tool_call_id") or "",
                "output": content or "",
            })
    return wire_messages


class OpenAIProvider:
    """OpenAI Responses API transport for planner requests."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        timeout_seconds: int = OPENAI_REQUEST_TIMEOUT_SECONDS,
    ):
        self.api_key = api_key or _load_openai_api_key()
        self.model = model or OPENAI_DEFAULT_MODEL
        configured_base_url = base_url or os.environ.get("OPENAI_BASE_URL")
        self.base_url = (configured_base_url or OPENAI_DEFAULT_BASE_URL).rstrip("/")
        self.timeout_seconds = timeout_seconds

    def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int | None = None,
        temperature: float | None = None,
        seed: int | None = None,
        thinking: bool | None = None,
        tools: list[dict[str, Any]] | None = None,
        messages: list[dict[str, Any]] | None = None,
        timeout_seconds: float | None = None,
    ) -> PlannerModelResponse:
        del thinking
        input_messages = messages if messages is not None else [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        payload: dict[str, Any] = {
            "model": self.model,
            "input": _openai_messages(input_messages),
        }
        if max_tokens is not None:
            payload["max_output_tokens"] = max_tokens
        if temperature is not None:
            payload["temperature"] = temperature
        if seed is not None:
            payload["seed"] = seed
        if tools is None:
            payload["text"] = {"format": {"type": "json_object"}}
        else:
            payload["tools"] = _openai_tools(tools)

        timeout = (
            min(self.timeout_seconds, timeout_seconds)
            if timeout_seconds is not None
            else self.timeout_seconds
        )
        if timeout <= 0:
            raise PlannerProviderError("planner request deadline elapsed")
        try:
            response = _cancellable_post(
                _openai_responses_url(self.base_url),
                control=getattr(self, "control", None),
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=timeout,
            )
        except requests.exceptions.Timeout as exc:
            raise PlannerProviderError("OpenAI planner request timed out") from exc
        except requests.exceptions.ConnectionError as exc:
            raise PlannerProviderError(
                f"OpenAI connection failed: {type(exc).__name__}"
            ) from exc
        except requests.RequestException as exc:
            raise PlannerProviderError(
                f"OpenAI planner request failed: {type(exc).__name__}"
            ) from exc

        if not (200 <= response.status_code < 300):
            raise PlannerProviderError(
                f"OpenAI returned a failed status: status_code={response.status_code}",
                http_status=response.status_code, body=response.text,
            )
        try:
            data = response.json()
        except (json.JSONDecodeError, ValueError) as exc:
            raise PlannerProviderResponseError(
                f"OpenAI response JSON parsing failed: {type(exc).__name__}"
            ) from exc

        content_parts: list[str] = []
        tool_calls: list[PlannerToolCall] = []
        output = data.get("output") if isinstance(data, dict) else None
        if not isinstance(output, list):
            raise PlannerProviderResponseError("OpenAI response does not contain an output list")
        for item in output:
            if not isinstance(item, dict):
                continue
            if item.get("type") == "function_call":
                tool_calls.append(PlannerToolCall(
                    name=item.get("name") if isinstance(item.get("name"), str) else "",
                    arguments=item.get("arguments"),
                    call_id=item.get("call_id") if isinstance(item.get("call_id"), str) else None,
                ))
            content = item.get("content")
            if content is None:
                continue
            if not isinstance(content, list):
                raise PlannerProviderResponseError("OpenAI response contains invalid message content")
            for part in content:
                if isinstance(part, dict) and part.get("type") == "output_text":
                    text = part.get("text")
                    if isinstance(text, str):
                        content_parts.append(text)

        finish_reason = data.get("status")
        incomplete = data.get("incomplete_details")
        if (
            finish_reason == "incomplete"
            and isinstance(incomplete, dict)
            and incomplete.get("reason") == "max_output_tokens"
        ):
            finish_reason = "length"
        return PlannerModelResponse(
            content="".join(content_parts),
            provider="openai",
            model=data.get("model", self.model),
            tool_calls=tuple(tool_calls),
            usage=data.get("usage"),
            finish_reason=finish_reason if isinstance(finish_reason, str) else None,
            raw_response=response.text,
        )

    def generate_messages(
        self,
        *,
        messages: list[dict[str, Any]],
        max_tokens: int | None = None,
        temperature: float | None = None,
        seed: int | None = None,
        thinking: bool | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> PlannerModelResponse:
        return self.generate(
            system_prompt="",
            user_prompt="",
            messages=messages,
            max_tokens=max_tokens, temperature=temperature, seed=seed,
            thinking=thinking,
            tools=tools,
        )


class GeminiProvider:
    """Google Gemini OpenAI-compatible Chat Completions API transport."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str | None = None,
        base_url: str | None = None,
        timeout_seconds: int = GEMINI_REQUEST_TIMEOUT_SECONDS,
        control: Any = None,
    ):
        if not api_key:
            raise ValueError("GeminiProvider에는 api_key가 필요합니다.")
        self.api_key = api_key
        self.model = model or GEMINI_DEFAULT_MODEL
        self.base_url = (base_url or GEMINI_DEFAULT_BASE_URL).rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.control = control

    def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int | None = None,
        temperature: float | None = None,
        seed: int | None = None,
        thinking: bool | None = None,
        tools: list[dict[str, Any]] | None = None,
        messages: list[dict[str, Any]] | None = None,
        timeout_seconds: float | None = None,
    ) -> PlannerModelResponse:
        url = f"{self.base_url}{GEMINI_CHAT_PATH}"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages if messages is not None else [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens
        if temperature is not None:
            payload["temperature"] = temperature
        if tools is None:
            payload["response_format"] = {"type": "json_object"}
        else:
            payload["tools"] = tools

        timeout = (min(self.timeout_seconds, timeout_seconds)
                   if timeout_seconds is not None else self.timeout_seconds)
        if timeout <= 0:
            raise PlannerProviderError("planner request deadline elapsed")
        try:
            response = _cancellable_post(
                url,
                control=self.control,
                headers=headers,
                json=payload,
                timeout=timeout,
            )
        except requests.exceptions.Timeout as exc:
            raise PlannerProviderError("Gemini 호출이 timeout되었습니다.") from exc
        except requests.exceptions.ConnectionError as exc:
            raise PlannerProviderError(f"Gemini 연결에 실패했습니다: {type(exc).__name__}") from exc
        except requests.RequestException as exc:
            raise PlannerProviderError(f"Gemini 호출 중 오류: {type(exc).__name__}") from exc

        if not (200 <= response.status_code < 300):
            raise PlannerProviderError(
                f"Gemini가 실패 status를 반환했습니다: status_code={response.status_code}",
                http_status=response.status_code, body=response.text,
            )
        try:
            data = response.json()
            choice = data["choices"][0]
            message = choice["message"]
        except (ValueError, TypeError, KeyError, IndexError):
            raise PlannerProviderResponseError("Invalid Gemini response envelope") from None
        if not isinstance(message, dict):
            raise PlannerProviderResponseError("Invalid Gemini response message")
        return PlannerModelResponse(
            content=message.get("content") or "",
            provider="gemini",
            model=data.get("model", self.model),
            tool_calls=_extract_tool_calls(message),
            usage=data.get("usage"),
            finish_reason=choice.get("finish_reason"),
            raw_response=response.text,
        )

    def generate_messages(
        self, *, messages: list[dict[str, Any]], max_tokens: int | None = None,
        temperature: float | None = None, seed: int | None = None,
        thinking: bool | None = None, tools: list[dict[str, Any]] | None = None,
    ) -> PlannerModelResponse:
        wire_messages = []
        for message in messages:
            item = dict(message)
            item.pop("tool_name", None)
            if item.get("role") == "assistant" and "tool_calls" in item:
                item["tool_calls"] = [
                    {
                        **call,
                        "function": {
                            **call["function"],
                            "arguments": json.dumps(call["function"]["arguments"], ensure_ascii=False)
                            if not isinstance(call["function"]["arguments"], str)
                            else call["function"]["arguments"],
                        },
                    }
                    for call in item["tool_calls"]
                ]
            wire_messages.append(item)
        return self.generate(
            system_prompt="", user_prompt="", messages=wire_messages,
            max_tokens=max_tokens, temperature=temperature, seed=seed,
            thinking=thinking, tools=tools,
        )


def _ollama_api_key_from_env() -> str:
    """.env를 로드하고 OLLAMA_API_KEY를 읽는다. 없으면 빈 문자열이다.

    A local Ollama server needs no credential, so a missing key must not stop the
    provider from being built. Ollama Cloud answers 401 by itself, which is a clearer
    failure than refusing to construct the client.
    """
    load_dotenv()
    return (os.environ.get("OLLAMA_API_KEY") or "").strip()


class OllamaProvider:
    """Ollama Cloud Chat API(`POST {base_url}/api/chat`) 호출만 담당한다.

    같은 provider가 로컬 Ollama(인증 없음)와 Ollama Cloud(Bearer 필요)를 모두 맡는다.
    서버 선택은 base_url이 하고, 인증은 key가 있을 때만 붙인다. key는 호출자가 넘긴
    값(Console의 provider 프로필에 저장된, DeepSeek과 같은 UI 입력)을 먼저 쓰고,
    없을 때만 환경변수 OLLAMA_API_KEY로 되돌아간다. 둘 다 없으면 Authorization 없이
    보내며, Cloud는 그때 401로 명확히 거절한다. 어떤 예외 메시지에도 key 값 자체를
    포함하지 않는다.
    """

    def __init__(
        self,
        *,
        model: str | None = None,
        base_url: str | None = None,
        timeout_seconds: int = OLLAMA_READ_TIMEOUT_SECONDS,
        api_key: str | None = None,
    ):
        self.api_key = (api_key or "").strip() or _ollama_api_key_from_env()
        self.model = model or OLLAMA_DEFAULT_MODEL
        base = (base_url or OLLAMA_DEFAULT_BASE_URL).rstrip("/")
        # This provider posts to {base}/api/chat, Ollama's native root. The Console's
        # Ollama preset carries the OpenAI-compatible /v1 suffix, so drop it rather than
        # requesting /v1/api/chat.
        if base.endswith("/v1"):
            base = base[: -len("/v1")].rstrip("/")
        self.base_url = base
        self.timeout_seconds = timeout_seconds

    def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int | None = None,
        temperature: float | None = None,
        seed: int | None = None,
        thinking: bool | None = None,
        tools: list[dict[str, Any]] | None = None,
        messages: list[dict[str, Any]] | None = None,
        timeout_seconds: float | None = None,
    ) -> PlannerModelResponse:
        url = f"{self.base_url}{OLLAMA_CHAT_PATH}"
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        payload = {
            "model": self.model,
            "messages": messages if messages is not None else [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "stream": False,
        }
        options = {}
        if max_tokens is not None:
            options["num_predict"] = max_tokens
        if temperature is not None:
            options["temperature"] = temperature
        if seed is not None:
            options["seed"] = seed
        if options:
            payload["options"] = options
        if thinking is not None:
            payload["think"] = thinking
        if tools is None:
            payload["format"] = "json"
        else:
            payload["tools"] = tools

        timeout = (min(self.timeout_seconds, timeout_seconds)
                   if timeout_seconds is not None else self.timeout_seconds)
        if timeout <= 0:
            raise PlannerProviderError("planner request deadline elapsed")
        try:
            response = _cancellable_post(
                url,
                control=getattr(self, "control", None),
                headers=headers,
                json=payload,
                timeout=(
                    min(OLLAMA_CONNECT_TIMEOUT_SECONDS, timeout),
                    timeout,
                ),
            )
        except requests.exceptions.Timeout as exc:
            raise PlannerProviderError(
                "Ollama Cloud 호출이 timeout되었습니다 "
                f"(timeout_seconds={self.timeout_seconds})."
            ) from exc
        except requests.exceptions.ConnectionError as exc:
            raise PlannerProviderError(
                f"Ollama Cloud 연결에 실패했습니다: {type(exc).__name__}"
            ) from exc
        except requests.RequestException as exc:
            raise PlannerProviderError(
                f"Ollama Cloud 호출 중 네트워크 오류가 발생했습니다: {type(exc).__name__}"
            ) from exc

        if not (200 <= response.status_code < 300):
            raise PlannerProviderError(
                "Ollama Cloud가 실패 status를 반환했습니다: "
                f"status_code={response.status_code}",
                http_status=response.status_code, body=response.text,
            )

        try:
            data = response.json()
        except (json.JSONDecodeError, ValueError) as exc:
            raise PlannerProviderResponseError(
                f"Ollama Cloud 응답 JSON 파싱에 실패했습니다: {type(exc).__name__}"
            ) from exc

        message = data.get("message") if isinstance(data, dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(message, dict) or (
            content is not None and not isinstance(content, str)
        ):
            raise PlannerProviderResponseError(
                "Ollama Cloud 응답에서 assistant message content를 찾을 수 없습니다."
            )

        usage = {
            name: data[field]
            for name, field in (("prompt_tokens", "prompt_eval_count"),
                                ("completion_tokens", "eval_count"))
            if type(data.get(field)) is int and data[field] >= 0
        }
        if len(usage) == 2:
            usage["total_tokens"] = usage["prompt_tokens"] + usage["completion_tokens"]
        return PlannerModelResponse(
            content=content or "",
            provider="ollama",
            model=data.get("model", self.model),
            tool_calls=_extract_tool_calls(message),
            usage=usage or None,
            finish_reason=data.get("done_reason"),
            raw_response=response.text,
        )

    def generate_messages(
        self, *, messages: list[dict[str, Any]], max_tokens: int | None = None,
        temperature: float | None = None, seed: int | None = None,
        thinking: bool | None = None, tools: list[dict[str, Any]] | None = None,
    ) -> PlannerModelResponse:
        wire_messages = []
        for message in messages:
            item = dict(message)
            item.pop("tool_call_id", None)
            if item.get("role") == "assistant" and "tool_calls" in item:
                item["tool_calls"] = [
                    {
                        "function": {
                            "name": call["function"]["name"],
                            "arguments": json.loads(call["function"]["arguments"])
                            if isinstance(call["function"]["arguments"], str)
                            else call["function"]["arguments"],
                        }
                    }
                    for call in item["tool_calls"]
                ]
            wire_messages.append(item)
        return self.generate(
            system_prompt="", user_prompt="", messages=wire_messages,
            max_tokens=max_tokens, temperature=temperature, seed=seed,
            thinking=thinking, tools=tools,
        )


def build_planner_provider(
    provider_name: str,
    *,
    model: str | None = None,
    api_key: str | None = None,
    base_url: str | None = None,
    timeout_seconds: int | None = None,
) -> PlannerProvider:
    """provider 이름에 맞는 `PlannerProvider`를 만든다.

    지원하지 않는 provider 값이 들어오면 조용히 fallback하지 않고 명확한
    `ValueError`를 낸다.
    """
    normalized = (provider_name or "").strip().lower()

    if normalized == "deepseek":
        if not api_key:
            raise ValueError("deepseek provider에는 api_key가 필요합니다.")
        kwargs: dict[str, Any] = {"api_key": api_key, "model": model}
        if timeout_seconds is not None:
            kwargs["timeout_seconds"] = timeout_seconds
        return DeepSeekProvider(**kwargs)

    if normalized == "openai":
        kwargs = {"api_key": api_key, "model": model, "base_url": base_url}
        if timeout_seconds is not None:
            kwargs["timeout_seconds"] = timeout_seconds
        return OpenAIProvider(**kwargs)

    if normalized == "gemini":
        if not api_key:
            raise ValueError("gemini provider에는 api_key가 필요합니다.")
        kwargs = {"api_key": api_key, "model": model, "base_url": base_url}
        if timeout_seconds is not None:
            kwargs["timeout_seconds"] = timeout_seconds
        return GeminiProvider(**kwargs)

    if normalized == "ollama":
        kwargs = {"model": model, "base_url": base_url, "api_key": api_key}
        if timeout_seconds is not None:
            kwargs["timeout_seconds"] = timeout_seconds
        return OllamaProvider(**kwargs)

    raise ValueError(
        f"알 수 없는 planner provider입니다: {provider_name!r} "
        f"(지원되는 provider: {SUPPORTED_PROVIDERS})"
    )


def build_planner_provider_chain(primary: dict, fallbacks: list[dict] | tuple[dict, ...] = ()):
    """Build an ordered provider chain from explicit, credential-backed profiles."""
    from tempera.agent.fallback import FallbackPlannerProvider

    profiles = (primary, *fallbacks)
    providers = []
    for profile in profiles:
        if not isinstance(profile, dict):
            raise ValueError("planner fallback profiles must be objects")
        name = str(profile.get("provider") or "").strip().lower()
        if name not in SUPPORTED_PROVIDERS:
            raise ValueError(f"unsupported planner provider: {name!r}")
        providers.append(build_planner_provider(
            name, model=profile.get("model"), api_key=profile.get("api_key") or provider_api_key(name),
            base_url=profile.get("base_url"), timeout_seconds=profile.get("timeout_seconds")))
    return FallbackPlannerProvider(providers) if len(providers) > 1 else providers[0]
