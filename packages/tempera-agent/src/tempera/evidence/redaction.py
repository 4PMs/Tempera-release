"""Lossy public artifact view: never expose runtime-owned secrets to model or disk."""
from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import quote_plus, unquote_plus, urlsplit, urlunsplit

from tempera.roe_rs.core.decision_unit import JsonMember, JsonObject
from tempera.roe_rs.core.sensitive_type import is_redaction_marker
from tempera.roe_rs.json.json_tree import serialize_json
from tempera.state.web_url import normalize_web_url, safe_display_url

SENSITIVE = (
    "authorization", "cookie", "password", "passwd", "token", "secret", "credential",
    "api_key", "apikey", "session", "csrf", "private_key", "set_cookie",
)
URL_FIELDS = frozenset({"url", "target_url", "source_url", "discovered_url", "location"})
ACTION_TEXT_FIELDS = frozenset(
    {"command", "command_summary", "performed_actions", "attempted_actions"}
)
REDACTED = "[REDACTED]"
_ASSIGNMENT = re.compile(
    r"(?i)(\b(?:token|password|passwd|secret|api[_-]?key|csrf[_-]?token|session(?:id)?)\b\s*[=:]\s*)[^\s&,;\"'<>]+"
)
_BEARER = re.compile(r"(?i)\bBearer\s+[^\s,;\"'<>]+")
_HTML_SECRET = re.compile(r"(?i)\b(?:name|id)\s*=\s*['\"]?[^'\"\s>]*(?:csrf|token|password|secret|session)")


def sensitive_key(key: str) -> bool:
    key = key.lower().replace("-", "_")
    return any(marker in key for marker in SENSITIVE)


def redact_url(url: str, known_secrets: tuple[str, ...] = ()) -> str:
    try:
        parsed = urlsplit(url)
        if not parsed.scheme or not parsed.netloc:
            return redact_text(url)
        safe_url = safe_display_url(normalize_web_url(url))
        for secret in known_secrets:
            if secret:
                safe_url = safe_url.replace(secret, REDACTED)
        return safe_url
    except ValueError:
        return REDACTED


def _redact_action_url(url: str, known_secrets: tuple[str, ...] = ()) -> str:
    try:
        parsed = urlsplit(url)
        if not parsed.scheme or not parsed.netloc:
            return _redact_action_text(url, known_secrets)
        hostname = parsed.hostname
        if hostname is None:
            return REDACTED
        hostname = hostname.encode("idna").decode("ascii").lower()
        if ":" in hostname and not hostname.startswith("["):
            hostname = f"[{hostname}]"
        port = parsed.port
        netloc = hostname if port is None else f"{hostname}:{port}"
        safe_query = _redact_query(parsed.query, known_secrets)
        safe_url = urlunsplit(
            (parsed.scheme.lower(), netloc, parsed.path or "/", safe_query, "")
        )
        for secret in known_secrets:
            if secret:
                safe_url = safe_url.replace(secret, REDACTED)
        return safe_url
    except (UnicodeError, ValueError):
        return REDACTED


def _redact_query(query: str, known_secrets: tuple[str, ...]) -> str:
    if not query:
        return ""
    redacted_parts: list[str] = []
    for part in query.split("&"):
        raw_key, separator, raw_value = part.partition("=")
        try:
            decoded_key = unquote_plus(raw_key)
            decoded_value = unquote_plus(raw_value)
        except (UnicodeError, ValueError):
            redacted_parts.append(REDACTED)
            continue
        if sensitive_key(decoded_key):
            safe_value = REDACTED
        else:
            safe_value = decoded_value
            for secret in known_secrets:
                if secret:
                    safe_value = safe_value.replace(secret, REDACTED)
        if safe_value == decoded_value:
            redacted_parts.append(part)
            continue
        encoded_value = quote_plus(safe_value, safe="[]")
        redacted_parts.append(f"{raw_key}{separator}{encoded_value}")
    return "&".join(redacted_parts)


def redact_text(value: str, known_secrets: tuple[str, ...] = ()) -> str:
    text = value
    for secret in known_secrets:
        if secret:
            text = text.replace(secret, REDACTED)
    if _HTML_SECRET.search(text):
        return REDACTED
    text = _BEARER.sub("Bearer " + REDACTED, text)
    text = _ASSIGNMENT.sub(lambda m: m.group(1) + REDACTED, text)
    # Scrub URLs embedded in error strings and free-form reasons.
    text = re.sub(r"https?://[^\s\"'<>]+", lambda m: redact_url(m.group(0), known_secrets), text)
    return text


def _redact_action_text(value: str, known_secrets: tuple[str, ...] = ()) -> str:
    text = value
    for secret in known_secrets:
        if secret:
            text = text.replace(secret, REDACTED)
    if _HTML_SECRET.search(text):
        return REDACTED
    text = _BEARER.sub("Bearer " + REDACTED, text)
    text = _ASSIGNMENT.sub(lambda m: m.group(1) + REDACTED, text)
    return re.sub(
        r"https?://[^\s\"'<>]+",
        lambda m: _redact_action_url(m.group(0), known_secrets),
        text,
    )


def redact(value: Any, *, known_secrets: tuple[str, ...] = (), field: str = "") -> Any:
    if field.lower() in {"session_ref", "principal_ref"}:
        if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
            return None
        if any(secret and secret in value for secret in known_secrets):
            return REDACTED
        return value
    if field.lower() == "available_session_refs" and isinstance(value, (list, tuple)):
        return [
            ref for ref in value
            if isinstance(ref, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", ref)
        ]
    if sensitive_key(field):
        if is_redaction_marker(value):
            return value
        return REDACTED
    if field.lower() == "content":
        return REDACTED
    if field.lower() == "body" and value is not None:
        return REDACTED
    if field.lower() == "query" and isinstance(value, dict):
        return {str(k): REDACTED for k in value}
    if isinstance(value, JsonObject):
        return JsonObject(tuple(
            JsonMember(
                redact_url(member.key, known_secrets)
                if member.key.startswith(("http://", "https://")) else member.key,
                redact(member.value, known_secrets=known_secrets, field=member.key),
            )
            for member in value.members
        ))
    if isinstance(value, dict):
        return {
            redact_url(str(k), known_secrets) if str(k).startswith(("http://", "https://")) else str(k):
                redact(v, known_secrets=known_secrets, field=str(k))
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [redact(v, known_secrets=known_secrets, field=field) for v in value]
    if isinstance(value, str):
        if field.lower() in URL_FIELDS:
            return redact_url(value, known_secrets)
        if field.lower() in ACTION_TEXT_FIELDS:
            return _redact_action_text(value, known_secrets)
        if field.lower() == "body_preview":
            try:
                parsed = json.loads(
                    value,
                    object_pairs_hook=lambda pairs: JsonObject(tuple(
                        JsonMember(key, child) for key, child in pairs
                    )),
                )
                if isinstance(parsed, (JsonObject, list)):
                    safe = redact(parsed, known_secrets=known_secrets)
                    return serialize_json(safe).decode("utf-8")
            except (ValueError, TypeError, UnicodeError):
                pass
        return redact_text(value, known_secrets)
    return value
