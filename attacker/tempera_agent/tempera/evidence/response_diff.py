"""Bounded HTTP response summaries and observation-only baseline comparison."""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from tempera.roe_rs.core.decision_unit import JsonMember, JsonObject
from tempera.roe_rs.json.json_tree import serialize_json
from tempera.state.web_url import web_url_without_query_values


@dataclass(frozen=True)
class HttpResponseSummary:
    status_code: int | None
    final_url: str
    content_type: str | None
    content_length: int | None
    captured_length: int
    body_sha256: str | None
    normalized_body_sha256: str | None
    body_truncated: bool
    title: str | None
    json_keys: tuple[str, ...]
    elapsed_ms: float

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["json_keys"] = list(self.json_keys)
        return value

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> HttpResponseSummary:
        data = dict(value)
        data["json_keys"] = tuple(data.get("json_keys") or ())
        return cls(**data)


@dataclass(frozen=True)
class ResponseDiff:
    changed_fields: tuple[str, ...]
    raw_body_changed: bool
    finding: None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "changed_fields": list(self.changed_fields),
            "raw_body_changed": self.raw_body_changed,
            "finding": None,
        }


def normalized_body_sha256(
    body: bytes,
    content_type: str | None,
    ignored_json_keys: tuple[str, ...],
) -> str:
    """Hash a body after removing only explicitly named JSON keys."""
    normalized = body
    if content_type and "json" in content_type.lower() and ignored_json_keys:
        try:
            parsed = json.loads(
                body.decode("utf-8"),
                object_pairs_hook=lambda pairs: JsonObject(tuple(
                    JsonMember(key, child) for key, child in pairs
                )),
            )
            ignored = frozenset(ignored_json_keys)

            def remove_keys(value: Any) -> Any:
                if isinstance(value, JsonObject):
                    return JsonObject(tuple(
                        JsonMember(member.key, remove_keys(member.value))
                        for member in sorted(value.members, key=lambda member: member.key)
                        if member.key not in ignored
                    ))
                if isinstance(value, list):
                    return [remove_keys(child) for child in value]
                return value

            normalized = serialize_json(remove_keys(parsed))
        except (UnicodeError, json.JSONDecodeError, TypeError, ValueError):
            pass
    return hashlib.sha256(normalized).hexdigest()


def response_baseline_key(action: Any) -> str:
    """Identify method/endpoint/principal/body variant without exposing values."""
    query_names = [
        name for name, _ in parse_qsl(urlsplit(action.url).query, keep_blank_values=True)
    ]
    query_names.extend(action.query)
    identity = {
        "method": action.method,
        "endpoint": web_url_without_query_values(action.url),
        "query_names": sorted(query_names),
        "principal": action.session_ref or "anonymous",
        "body_kind": action.body_kind,
        "body_variant": action.wire_body_hash(),
    }
    digest = hashlib.sha256(
        json.dumps(identity, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return f"response_baseline_{digest}"


def compare_response_summaries(
    baseline: HttpResponseSummary, current: HttpResponseSummary
) -> ResponseDiff:
    """Compare bounded metadata without interpreting any difference as a finding."""
    comparable_fields = (
        "status_code",
        "final_url",
        "content_type",
        "content_length",
        "captured_length",
        "normalized_body_sha256",
        "body_truncated",
        "title",
        "json_keys",
    )
    changed = tuple(
        field
        for field in comparable_fields
        if getattr(baseline, field) != getattr(current, field)
    )
    return ResponseDiff(
        changed_fields=changed,
        raw_body_changed=baseline.body_sha256 != current.body_sha256,
    )
