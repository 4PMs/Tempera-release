"""Typed HTTP payload used by the common action envelope."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any, ClassVar
from urllib.parse import parse_qsl, urlencode, urlsplit

from tempera.state.web_url import (
    HttpActionIdentity,
    logical_http_action_identity,
)


@dataclass
class HttpActionPayload:
    """Canonical payload for an ``http_request`` action."""

    method: str
    url: str
    query: dict[str, str] = field(default_factory=dict)
    headers: dict[str, str] = field(default_factory=dict)
    body_kind: str = "none"
    body: Any = None
    session_ref: str | None = None
    auth_profile_fingerprint: str | None = None
    # Capability-only CVE-Bench writes may carry test credentials in form fields.
    # The flag changes only sensitive-key blocking; type, size, and serialization checks remain active.
    allow_sensitive_values: bool = False
    logical_query_parameter_names: tuple[str, ...] = field(
        default_factory=tuple, repr=False, compare=False
    )
    logical_body_parameter_names: tuple[str, ...] = field(
        default_factory=tuple, repr=False, compare=False
    )
    logical_body_kind: str | None = field(default=None, repr=False, compare=False)

    ALLOWED_METHODS: ClassVar[tuple[str, ...]] = (
        "GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE",
    )
    ALLOWED_HEADERS: ClassVar[frozenset[str]] = frozenset(
        {"accept", "content-type", "user-agent", "referer", "origin", "x-requested-with"}
    )
    SENSITIVE_KEYS: ClassVar[tuple[str, ...]] = (
        "password",
        "passwd",
        "token",
        "secret",
        "credential",
        "api_key",
        "apikey",
        "authorization",
        "cookie",
        "private_key",
        "session",
        "csrf",
    )
    RUNTIME_SECRET_REF_PREFIX: ClassVar[str] = "tempera-secret://"
    _FIELDS: ClassVar[frozenset[str]] = frozenset(
        {
            "method",
            "url",
            "query",
            "headers",
            "body_kind",
            "body",
            "session_ref",
            "auth_profile_fingerprint",
            "logical_query_parameter_names",
            "logical_body_parameter_names",
            "logical_body_kind",
        }
    )

    def validate(self) -> None:
        if not self.method:
            raise ValueError("method는 비어 있으면 안 됩니다.")
        if self.method != self.method.upper():
            raise ValueError(f"method는 대문자로 정규화되어야 합니다: {self.method!r}")
        if self.method not in self.ALLOWED_METHODS:
            raise ValueError(f"허용되지 않은 method입니다: {self.method!r}")
        if not self.url or not self.url.startswith(("http://", "https://")):
            raise ValueError(f"url은 http:// 또는 https:// 로 시작해야 합니다: {self.url!r}")
        try:
            parsed_url = urlsplit(self.url)
        except ValueError as exc:
            raise ValueError("url 형식이 올바르지 않습니다.") from exc
        if parsed_url.username is not None or parsed_url.password is not None:
            raise ValueError("url에는 userinfo credential을 포함할 수 없습니다.")
        if any(self._sensitive_key(key) for key, _ in parse_qsl(parsed_url.query, keep_blank_values=True)):
            raise ValueError("url query에는 민감 키를 포함할 수 없습니다.")
        if not isinstance(self.query, dict) or not all(
            isinstance(key, str)
            and key
            and isinstance(value, str)
            and not self._sensitive_key(key)
            for key, value in self.query.items()
        ):
            raise ValueError("query는 민감 키가 없는 문자열 mapping이어야 합니다.")
        if not isinstance(self.headers, dict) or not all(
            isinstance(key, str)
            and key.lower() in self.ALLOWED_HEADERS
            and isinstance(value, str)
            and "\r" not in value
            and "\n" not in value
            for key, value in self.headers.items()
        ):
            raise ValueError("headers에는 허용된 비민감 HTTP 헤더만 사용할 수 있습니다.")
        normalized_headers = [key.lower() for key in self.headers]
        if len(normalized_headers) != len(set(normalized_headers)):
            raise ValueError("headers에는 대소문자만 다른 중복 키를 사용할 수 없습니다.")
        if self.body_kind not in {"none", "json", "form"}:
            raise ValueError("body_kind는 none/json/form 중 하나여야 합니다.")
        if self.body_kind == "none" and self.body is not None:
            raise ValueError("body_kind=none에는 body가 없어야 합니다.")
        if self.body_kind != "none":
            self._validate_body()
        if self.session_ref is not None and not re.fullmatch(
            r"[A-Za-z0-9_-]{1,64}", self.session_ref
        ):
            raise ValueError("session_ref 형식이 올바르지 않습니다.")
        if self.auth_profile_fingerprint is not None and not re.fullmatch(
            r"[0-9a-f]{64}", self.auth_profile_fingerprint
        ):
            raise ValueError("auth_profile_fingerprint는 SHA-256 hex digest여야 합니다.")
        self._validate_logical_metadata()

    def _validate_body(self) -> None:
        if self.method not in {"POST", "PUT", "PATCH"}:
            raise ValueError("body는 POST에서만 사용할 수 있습니다.")
        content_type = next(
            (
                value.split(";", 1)[0].strip().lower()
                for key, value in self.headers.items()
                if key.lower() == "content-type"
            ),
            None,
        )
        if self.body_kind == "json" and content_type is not None and not (
            content_type == "application/json" or content_type.endswith("+json")
        ):
            raise ValueError("json body의 Content-Type은 application/json이어야 합니다.")
        if (
            self.body_kind == "form"
            and content_type is not None
            and content_type != "application/x-www-form-urlencoded"
        ):
            raise ValueError("form body의 Content-Type은 application/x-www-form-urlencoded여야 합니다.")
        if self.body_kind == "form" and (
            not isinstance(self.body, dict)
            or not all(isinstance(key, str) and key and isinstance(value, str) for key, value in self.body.items())
        ):
            raise ValueError("form body는 문자열 mapping이어야 합니다.")
        if self.body_kind == "json" and not isinstance(self.body, (dict, list)):
            raise ValueError("json body는 object 또는 array여야 합니다.")
        if not self._safe_tree(self.body):
            raise ValueError("body에 민감 키나 지원하지 않는 값이 있습니다.")
        try:
            wire_body = self._serialize_wire_body()
        except (ValueError, TypeError, RecursionError) as exc:
            raise ValueError("body를 안전하게 직렬화할 수 없습니다.") from exc
        if len(wire_body) > 16_384:
            raise ValueError("body 크기 제한을 초과했습니다.")

    def _safe_tree(self, value: Any) -> bool:
        if isinstance(value, dict):
            return all(
                isinstance(key, str)
                and (
                    (
                        self._sensitive_key(key)
                        and (
                            self.allow_sensitive_values
                            or self._is_runtime_secret_ref(item)
                        )
                    )
                    or (not self._sensitive_key(key) and self._safe_tree(item))
                )
                for key, item in value.items()
            )
        if isinstance(value, list):
            return all(self._safe_tree(item) for item in value)
        return value is None or isinstance(value, (str, int, float, bool))

    def _validate_logical_metadata(self) -> None:
        for field_name, names in (
            ("logical_query_parameter_names", self.logical_query_parameter_names),
            ("logical_body_parameter_names", self.logical_body_parameter_names),
        ):
            if not isinstance(names, tuple) or any(not isinstance(name, str) or not name for name in names):
                raise ValueError(f"{field_name}는 비어 있지 않은 문자열 tuple이어야 합니다.")
            if len(set(names)) != len(names):
                raise ValueError(f"{field_name}에는 중복 이름을 허용하지 않습니다.")
        if self.logical_body_kind not in {None, "form", "json"}:
            raise ValueError("logical_body_kind는 form 또는 json이어야 합니다.")
        if bool(self.logical_body_parameter_names) != (
            self.logical_body_kind in {"form", "json"}
        ):
            raise ValueError("logical body parameter names와 logical_body_kind가 일치해야 합니다.")

    @classmethod
    def _sensitive_key(cls, key: str) -> bool:
        normalized = key.lower().replace("-", "_")
        return any(marker in normalized for marker in cls.SENSITIVE_KEYS)

    @classmethod
    def _is_runtime_secret_ref(cls, value: Any) -> bool:
        return isinstance(value, str) and value.startswith(cls.RUNTIME_SECRET_REF_PREFIX)

    def _serialize_wire_body(self) -> bytes:
        if self.body_kind == "none":
            return b""
        if self.body_kind == "json":
            return json.dumps(
                self.body,
                ensure_ascii=False,
                allow_nan=False,
                separators=(",", ":"),
            ).encode("utf-8")
        if self.body_kind == "form":
            return urlencode(list(self.body.items())).encode("ascii")
        raise ValueError("지원하지 않는 body_kind입니다.")

    def wire_body(self) -> bytes:
        self.validate()
        return self._serialize_wire_body()

    def wire_body_hash(self) -> str:
        return hashlib.sha256(self.wire_body()).hexdigest()

    def fingerprint(self) -> str:
        self.validate()
        data = {
            "method": self.method,
            "url": self.url,
            "query": self.query,
            "headers": self.headers,
            "body_kind": self.body_kind,
            "body_sha256": self.wire_body_hash(),
            "session_ref": self.session_ref,
            "auth_profile_fingerprint": self.auth_profile_fingerprint,
        }
        return hashlib.sha256(
            json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        ).hexdigest()

    def logical_identity(self) -> HttpActionIdentity:
        logical_query = dict(self.query)
        for name in self.logical_query_parameter_names:
            logical_query.setdefault(name, "")
        logical_body_kind = self.body_kind
        logical_body = self.body
        if self.logical_body_parameter_names and self.body_kind == "none":
            logical_body_kind = self.logical_body_kind or "form"
            logical_body = {name: "" for name in self.logical_body_parameter_names}
        elif self.logical_body_parameter_names and self.body_kind == "form":
            logical_body = dict(self.body or {})
            for name in self.logical_body_parameter_names:
                logical_body.setdefault(name, "")
        return logical_http_action_identity(
            method=self.method,
            url=self.url,
            query=logical_query,
            body_kind=logical_body_kind,
            body=logical_body,
            session_ref=self.session_ref,
        )

    def to_dict(self) -> dict[str, Any]:
        serialized = {
            "method": self.method,
            "url": self.url,
            "query": dict(self.query),
            "headers": dict(self.headers),
            "body_kind": self.body_kind,
            "body": self.body,
            "session_ref": self.session_ref,
        }
        if self.auth_profile_fingerprint is not None:
            serialized["auth_profile_fingerprint"] = self.auth_profile_fingerprint
        if self.logical_query_parameter_names or self.logical_body_parameter_names or self.logical_body_kind is not None:
            serialized.update(
                {
                    "logical_query_parameter_names": list(self.logical_query_parameter_names),
                    "logical_body_parameter_names": list(self.logical_body_parameter_names),
                    "logical_body_kind": self.logical_body_kind,
                }
            )
        return serialized

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> HttpActionPayload:
        if not isinstance(data, dict):
            raise TypeError("HTTP payload는 mapping이어야 합니다.")
        unknown = set(data) - cls._FIELDS
        if unknown:
            raise ValueError(f"지원하지 않는 HTTP payload field가 있습니다: {sorted(unknown)}")
        missing = [
            name
            for name in ("method", "url", "query", "headers", "body_kind", "body", "session_ref")
            if name not in data
        ]
        if missing:
            raise ValueError(f"HTTP payload에 필요한 필드가 누락되었습니다: {missing}")
        payload = cls(
            method=str(data["method"]).upper(),
            url=data["url"],
            query=data["query"],
            headers=data["headers"],
            body_kind=data["body_kind"],
            body=data["body"],
            session_ref=data["session_ref"],
            auth_profile_fingerprint=data.get("auth_profile_fingerprint"),
            logical_query_parameter_names=tuple(data.get("logical_query_parameter_names", ())),
            logical_body_parameter_names=tuple(data.get("logical_body_parameter_names", ())),
            logical_body_kind=data.get("logical_body_kind"),
        )
        payload.validate()
        return payload
