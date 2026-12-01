"""Remote Ollama connection options port.

Source: artex_kor@556495c52ce724f02858b02d0efd61af93dcac1b,
ollamaendpoint/options.go (GNU Affero General Public License v3).
Translated to Python on 2026-11-26.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from urllib.parse import urlsplit, urlunsplit

REMOTE = "ollama-remote"


@dataclass(frozen=True)
class Options:
    auth_mode: str = ""
    max_concurrent: int = 0
    queue_timeout_seconds: int = 0
    request_timeout_seconds: int = 0

    def resolved(self) -> Options:
        return replace(
            self,
            auth_mode=self.auth_mode or "none",
            max_concurrent=self.max_concurrent or 1,
            queue_timeout_seconds=self.queue_timeout_seconds or 120,
            request_timeout_seconds=self.request_timeout_seconds or 600,
        )

    def validate(self) -> None:
        value = self.resolved()
        if value.auth_mode not in ("none", "bearer"):
            raise ValueError("remote Ollama auth_mode must be none or bearer")
        if not 1 <= value.max_concurrent <= 8:
            raise ValueError("remote Ollama max_concurrent must be between 1 and 8")
        if not 1 <= value.queue_timeout_seconds <= 3600:
            raise ValueError("remote Ollama queue timeout must be between 1 and 3600 seconds")
        if not 5 <= value.request_timeout_seconds <= 7200:
            raise ValueError("remote Ollama request timeout must be between 5 and 7200 seconds")


def normalize_url(raw: str) -> str:
    value = raw.strip()
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError("remote Ollama requires an explicit HTTP(S) server URL without userinfo, query or fragment")
    try:
        parsed = urlsplit(value)
        host = parsed.hostname
        _ = parsed.port
    except ValueError as exc:
        raise ValueError("remote Ollama requires an explicit HTTP(S) server URL without userinfo, query or fragment") from exc
    if (parsed.scheme not in ("http", "https") or not host or parsed.username is not None
            or parsed.password is not None or parsed.query or parsed.fragment):
        raise ValueError("remote Ollama requires an explicit HTTP(S) server URL without userinfo, query or fragment")
    path = parsed.path.rstrip("/")
    if path.endswith("/chat/completions"):
        path = path.removesuffix("/chat/completions")
    if not path.endswith("/v1"):
        path += "/v1"
    return urlunsplit((parsed.scheme, parsed.netloc.lower(), path, "", ""))


def same_server(a: str, b: str) -> bool:
    try:
        return normalize_url(a) == normalize_url(b)
    except ValueError:
        return False


def reuse_key(old_format: str, old_url: str, old: Options,
              new_url: str, next_options: Options) -> bool:
    return (old_format == REMOTE and old.resolved().auth_mode == "bearer"
            and next_options.resolved().auth_mode == "bearer"
            and same_server(old_url, new_url))
