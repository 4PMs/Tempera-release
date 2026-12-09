"""Apply ROE-RS decisions before a target response enters agent records."""

from __future__ import annotations

import ipaddress
import math
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit

from tempera.executor.container_shell_executor import ContainerShellExecutionResult
from tempera.roe_rs.core.judge import JudgmentError
from tempera.roe_rs.core.model_client import ModelClient, ModelClientError
from tempera.roe_rs.json.json_filter import filter_json_body, filter_parsed_json
from tempera.roe_rs.json.json_mask import MaskError, UncertainDecision
from tempera.roe_rs.json.json_parse import ResponseParseError
from tempera.roe_rs.json.json_units import UnitizationError
from tempera.roe_rs.local_mask import is_masked_assignment, mask_body_locally, mask_text
from tempera.roe_rs.core.timing import write_timing
from tempera.roe_rs.text.text_mask import TextMaskError, reconstruct_text
from tempera.roe_rs.text.text_units import TextUnitError, prepare_text

FILTER_TIMEOUT = "filter_timeout"
FILTER_UNCERTAIN = "filter_uncertain"
FILTER_MODEL_UNAVAILABLE = "filter_model_unavailable"
FILTER_INVALID_MODEL_RESPONSE = "filter_invalid_model_response"
FILTER_INPUT_REJECTED = "filter_input_rejected"
FILTER_UNSUPPORTED_CONTENT = "filter_unsupported_content"
FILTER_INTERNAL_ERROR = "filter_internal_error"
FILTER_ERROR_CODES = frozenset(
    {
        FILTER_TIMEOUT,
        FILTER_UNCERTAIN,
        FILTER_MODEL_UNAVAILABLE,
        FILTER_INVALID_MODEL_RESPONSE,
        FILTER_INPUT_REJECTED,
        FILTER_UNSUPPORTED_CONTENT,
        FILTER_INTERNAL_ERROR,
    }
)


class ResponseFilterError(Exception):
    """A target response cannot safely be passed to the agent."""

    def __init__(self, code: str = FILTER_INTERNAL_ERROR) -> None:
        # Persist only stable diagnostic codes. Exception messages, model output,
        # and response contents may contain material that ROE-RS must withhold.
        self.code = code if code in FILTER_ERROR_CODES else FILTER_INTERNAL_ERROR
        super().__init__(self.code)


def _error_chain(exc: BaseException) -> tuple[BaseException, ...]:
    """Return exception causes, including urllib's separately stored reason."""
    chain: list[BaseException] = []
    pending: list[BaseException] = [exc]
    seen: set[int] = set()
    while pending:
        current = pending.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        chain.append(current)
        cause = current.__cause__ or current.__context__
        if cause is not None:
            pending.append(cause)
        reason = getattr(current, "reason", None)
        if isinstance(reason, BaseException):
            pending.append(reason)
    return tuple(chain)


def _classify_filter_error(exc: BaseException) -> str:
    """Map unsafe implementation details to a small, non-sensitive taxonomy."""
    if isinstance(exc, ResponseFilterError):
        return exc.code
    chain = _error_chain(exc)
    if any(isinstance(item, TimeoutError) for item in chain):
        return FILTER_TIMEOUT
    if any(isinstance(item, UncertainDecision) for item in chain):
        return FILTER_UNCERTAIN
    if isinstance(exc, ModelClientError):
        if any(isinstance(item, (HTTPError, URLError, OSError)) for item in chain[1:]):
            return FILTER_MODEL_UNAVAILABLE
        return FILTER_INVALID_MODEL_RESPONSE
    if isinstance(exc, (JudgmentError, MaskError, TextMaskError)):
        return FILTER_INVALID_MODEL_RESPONSE
    if isinstance(
        exc,
        (ResponseParseError, TextUnitError, UnitizationError, UnicodeError),
    ):
        return FILTER_INPUT_REJECTED
    return FILTER_INTERNAL_ERROR


class RoeRsResponseFilter:
    def __init__(
        self,
        roe_text: str,
        model_client: ModelClient,
        *,
        max_text_chars: int = 65536,
        max_text_line_chars: int = 4096,
        preserve_masked_keys: bool = False,
        masking_mode: str = "full",
    ) -> None:
        if not roe_text.strip():
            raise ValueError("roe_rs.roe_path must contain non-empty ROE text")
        if max_text_chars <= 0 or max_text_line_chars <= 0:
            raise ValueError("text capture limits must be positive")
        if masking_mode not in {"full", "fast", "benchmark"}:
            raise ValueError("roe_rs.masking_mode must be 'full', 'fast' or 'benchmark'")
        self.roe_text = roe_text
        self.model_client = model_client
        self.max_text_chars = max_text_chars
        self.max_text_line_chars = max_text_line_chars
        self.preserve_masked_keys = preserve_masked_keys
        self.masking_mode = masking_mode

    def filter(
        self,
        body: bytes,
        content_type: str | None,
        *,
        truncated: bool,
        encoding: str | None = None,
    ) -> bytes:
        write_timing("filter_start", mode=self.masking_mode, content_type=content_type or "")
        if truncated:
            raise ResponseFilterError(FILTER_INPUT_REJECTED)
        if not body:
            return b""
        # Inside the trust boundary and before any model: secrets, credentials and e-mail addresses become typed placeholders
        # (keys and structure stay). The screener model, which may be external, only ever sees the masked text.
        started_at = time.perf_counter()
        body = mask_body_locally(body, encoding)
        write_timing("filter_rule_mask_end", mode=self.masking_mode,
                     elapsed_ms=round((time.perf_counter() - started_at) * 1000, 1))
        media_type = (content_type or "").partition(";")[0].strip().lower()
        try:
            if media_type in {"application/json", "text/json"} or media_type.endswith("+json"):
                if self.masking_mode == "fast":
                    return self._fast_masked_text(body, encoding).encode("utf-8")
                return filter_json_body(
                    body, content_type or "", self.roe_text, self.model_client
                )
            if media_type.startswith("text/") or media_type in {
                "application/xml", "application/xhtml+xml", "application/javascript",
            }:
                text = body.decode(encoding or "utf-8", errors="strict")
                return self.filter_text(text, source="http_body").encode("utf-8")
            raise ResponseFilterError(FILTER_UNSUPPORTED_CONTENT)
        except ResponseFilterError:
            raise
        except Exception as exc:  # noqa: BLE001 - fail closed on any model or masking failure.
            # Never attach model output or the original response to a persisted error.
            raise ResponseFilterError(_classify_filter_error(exc)) from None

    def filter_text(self, text: str, *, source: str) -> str:
        """Judge complete lines; never split a sensitive value across units.

        With ``preserve_masked_keys`` the lines that are only ``KEY=[REDACTED:...]`` (their values already removed locally) are not
        sent to the screener and stay as they are, in place; the stretches between them are screened as usual. An operator turns
        this on to keep the evidence that a secret-named key was exposed without keeping what it held.
        """
        if not text:
            return ""
        if self.masking_mode == "fast":
            return self._fast_masked_text(text, source=source)
        if not self.preserve_masked_keys:
            return self._screen_text(text, source=source)
        segments: list[tuple[bool, list[str]]] = []
        for line in text.split(chr(10)):
            kept = is_masked_assignment(line)
            if segments and segments[-1][0] == kept:
                segments[-1][1].append(line)
            else:
                segments.append((kept, [line]))
        parts = []
        for kept, lines in segments:
            block = chr(10).join(lines)
            parts.append(block if kept or not block.strip() else self._screen_text(block, source=source))
        return chr(10).join(parts)

    def _screen_text(self, text: str, *, source: str) -> str:
        try:
            prepared = prepare_text(
                text,
                source=source,
                max_text_chars=self.max_text_chars,
                max_text_line_chars=self.max_text_line_chars,
            )
            masked_body = filter_parsed_json(
                prepared.parsed, self.roe_text, self.model_client
            )
            return reconstruct_text(masked_body, line_count=prepared.line_count)
        except Exception as exc:  # noqa: BLE001 - fail closed on any model or masking failure.
            raise ResponseFilterError(_classify_filter_error(exc)) from None

    def _fast_masked_text(self, value: str | bytes, encoding: str | None = None, *, source: str = "http_body") -> str:
        started_at = time.perf_counter()
        try:
            text = value.decode(encoding or "utf-8", errors="strict") if isinstance(value, bytes) else value
            if len(text) > self.max_text_chars or any(len(line) > self.max_text_line_chars for line in text.split("\n")):
                raise ResponseFilterError(FILTER_INPUT_REJECTED)
            result = mask_text(text)
        except ResponseFilterError:
            raise
        except (UnicodeError, TypeError):
            raise ResponseFilterError(FILTER_INPUT_REJECTED) from None
        write_timing("filter_rule_mask_end", mode=self.masking_mode, source=source,
                     elapsed_ms=round((time.perf_counter() - started_at) * 1000, 1))
        return result

    def filter_shell_result(
        self, result: ContainerShellExecutionResult
    ) -> ContainerShellExecutionResult:
        """Return a safe shell result before State or Evidence sees output text."""
        response = dict(result.response)
        try:
            for field in ("stdout", "stderr"):
                value = response.get(field, "")
                if not isinstance(value, str):
                    raise ResponseFilterError(FILTER_INPUT_REJECTED)
                response[field] = self.filter_text(value, source=f"shell_{field}")
            error = (
                self.filter_text(result.error, source="shell_error")
                if result.error is not None else None
            )
            return replace(result, response=response, error=error)
        except ResponseFilterError:
            return replace(
                result,
                response={
                    "exit_code": response.get("exit_code"),
                    "stdout": "",
                    "stderr": "",
                    "success": False,
                },
                error="ROE-RS output filter failed",
            )


@dataclass(frozen=True)
class ResponseFilterConfig:
    roe_text: str = field(repr=False)
    model: str
    base_url: str
    timeout: float
    decision_model: bool
    max_text_chars: int
    max_text_line_chars: int
    api: str = "ollama"
    api_key_env: str | None = None
    preserve_masked_keys: bool = False
    masking_mode: str = "full"


@dataclass(frozen=True)
class FilterSettings:
    roe_path: str = field(repr=False)
    model: str
    base_url: str
    timeout: float
    decision_model: bool
    max_text_chars: int
    max_text_line_chars: int
    api: str = "ollama"
    api_key_env: str | None = None
    preserve_masked_keys: bool = False
    masking_mode: str = "full"


def _inside_trust_boundary(base_url: str) -> bool:
    """A loopback, private-network or local-name screener address; anything else is an external service."""
    host = (urlsplit(base_url).hostname or "").lower()
    if not host:
        return False
    if host in ("localhost", "host.docker.internal") or "." not in host.strip("."):
        return True
    if host.endswith((".local", ".internal", ".lan", ".localdomain")):
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_loopback or address.is_private or address.is_link_local


def parse_filter_settings(config: Any) -> FilterSettings | None:
    """Validate inline settings without accessing the configured policy path."""
    if config is None:
        return None
    if not isinstance(config, dict):
        raise ValueError("roe_rs must be a mapping")  # noqa: TRY004
    enabled = config.get("enabled", False)
    if not isinstance(enabled, bool):
        raise ValueError("roe_rs.enabled must be a boolean")  # noqa: TRY004
    if not enabled:
        return None
    path_value = config.get("roe_path")
    model = config.get("model", "qwen3:8b")
    base_url = config.get("base_url", "http://127.0.0.1:11434")
    timeout = config.get("timeout_seconds", 120)
    decision_model = config.get("decision_model", False)
    max_text_chars = config.get("max_text_chars", 65536)
    max_text_line_chars = config.get("max_text_line_chars", 4096)
    if not isinstance(path_value, str) or not path_value.strip():
        raise ValueError("roe_rs.roe_path must be a non-empty path")
    if not isinstance(model, str) or not model.strip():
        raise ValueError("roe_rs.model must be a non-empty string")
    if not isinstance(base_url, str) or not base_url.startswith(("http://", "https://")):
        raise ValueError("roe_rs.base_url must be an HTTP URL")
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("roe_rs.timeout_seconds must be a finite positive number")
    if not isinstance(decision_model, bool):
        raise ValueError("roe_rs.decision_model must be a boolean")  # noqa: TRY004
    for name, limit in (("max_text_chars", max_text_chars), ("max_text_line_chars", max_text_line_chars)):
        if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
            raise ValueError(f"roe_rs.{name} must be a positive integer")
    api = config.get("api", "ollama")
    api_key_env = config.get("api_key_env")
    if api not in ("ollama", "openai"):
        raise ValueError("roe_rs.api must be 'ollama' or 'openai'")
    if not _inside_trust_boundary(base_url) and config.get("allow_external_screener") is not True:
        raise ValueError("roe_rs.base_url is outside the trust boundary: customer data must not go to an external screener; "
                         "set roe_rs.allow_external_screener: true only for synthetic or explicitly approved data")
    if api == "openai" and (decision_model or not isinstance(api_key_env, str) or not api_key_env.strip()):
        raise ValueError("roe_rs.api 'openai' needs roe_rs.api_key_env and does not support decision_model")
    preserve = config.get("preserve_masked_keys", False)
    if not isinstance(preserve, bool):
        raise ValueError("roe_rs.preserve_masked_keys must be a boolean")  # noqa: TRY004
    masking_mode = config.get("masking_mode", "full")
    if masking_mode not in {"full", "fast", "benchmark"}:
        raise ValueError("roe_rs.masking_mode must be 'full', 'fast' or 'benchmark'")
    return FilterSettings(path_value, model, base_url, float(timeout), decision_model,
                          max_text_chars, max_text_line_chars, api, api_key_env, preserve, masking_mode)


def read_filter_config(config: Any, *, base_dir: Path) -> ResponseFilterConfig | None:
    """Load the actual policy for an explicit check or response filter."""
    settings = parse_filter_settings(config)
    if settings is None:
        return None
    roe_path = Path(settings.roe_path)
    if not roe_path.is_absolute():
        roe_path = base_dir / roe_path
    roe_text = roe_path.read_bytes().decode("utf-8")
    if not roe_text.strip():
        raise ValueError("roe_rs.roe_path must contain non-empty ROE text")
    return ResponseFilterConfig(roe_text, settings.model, settings.base_url, settings.timeout,
                                settings.decision_model, settings.max_text_chars,
                                settings.max_text_line_chars, settings.api, settings.api_key_env,
                                settings.preserve_masked_keys, settings.masking_mode)


def build_response_filter(config: Any, *, base_dir: Path) -> RoeRsResponseFilter | None:
    spec = read_filter_config(config, base_dir=base_dir)
    if spec is None:
        return None
    client = None if spec.masking_mode == "fast" else ModelClient(
        base_url=spec.base_url, model=spec.model, timeout=spec.timeout,
        decision_model=spec.decision_model, api=spec.api, api_key_env=spec.api_key_env)
    return RoeRsResponseFilter(
        spec.roe_text,
        client,
        max_text_chars=spec.max_text_chars, max_text_line_chars=spec.max_text_line_chars,
        preserve_masked_keys=spec.preserve_masked_keys, masking_mode=spec.masking_mode,
    )
