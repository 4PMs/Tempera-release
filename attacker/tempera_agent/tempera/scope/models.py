"""Scope-policy models and normalized action targets."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, ClassVar


@dataclass(frozen=True)
class NormalizedTarget:
    action_type: str
    method: str | None = None
    protocol: str | None = None
    host: str | None = None
    port: int | None = None
    path: str | None = None
    query_parameter_names: tuple[str, ...] = ()
    body_parameter_names: tuple[str, ...] = ()
    session_ref: str | None = None
    container_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "action_type": self.action_type,
            "method": self.method,
            "protocol": self.protocol,
            "host": self.host,
            "port": self.port,
            "path": self.path,
            "query_parameter_names": list(self.query_parameter_names),
            "body_parameter_names": list(self.body_parameter_names),
            "session_ref": self.session_ref,
            "container_id": self.container_id,
        }


@dataclass(frozen=True)
class HttpScopeRule:
    """Optional exact HTTP constraints layered on the legacy origin scope."""

    rule_id: str
    host: str | None = None
    protocol: str | None = None
    port: int | None = None
    method: str | None = None
    path: str | None = None
    query_parameter_names: tuple[str, ...] | None = None
    body_parameter_names: tuple[str, ...] | None = None
    session_ref: str | None = None

    _FIELDS: ClassVar[frozenset[str]] = frozenset(
        {
            "rule_id", "host", "protocol", "port", "method", "path",
            "query_parameter_names", "body_parameter_names", "session_ref",
        }
    )

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> HttpScopeRule:
        if not isinstance(data, dict):
            raise TypeError("scope.http_rules entry must be a mapping")
        unknown = set(data) - cls._FIELDS
        if unknown:
            raise ValueError(f"unsupported scope.http_rules fields: {sorted(unknown)}")
        rule_id = data.get("rule_id")
        if not isinstance(rule_id, str) or not rule_id:
            raise ValueError("scope.http_rules.rule_id must be a non-empty string")

        def optional_string(name: str, *, transform=None) -> str | None:
            value = data.get(name)
            if value is None:
                return None
            if not isinstance(value, str) or not value:
                raise ValueError(f"scope.http_rules.{name} must be a non-empty string")
            return transform(value) if transform is not None else value

        def optional_names(name: str) -> tuple[str, ...] | None:
            value = data.get(name)
            if value is None:
                return None
            if not isinstance(value, list) or any(
                not isinstance(item, str) or not item for item in value
            ):
                raise ValueError(f"scope.http_rules.{name} must be a string list")
            if len(value) != len(set(value)):
                raise ValueError(f"scope.http_rules.{name} must not contain duplicates")
            return tuple(sorted(value))

        port = data.get("port")
        if port is not None and (
            isinstance(port, bool) or not isinstance(port, int) or port <= 0
        ):
            raise ValueError("scope.http_rules.port must be a positive integer")
        path = optional_string("path")
        if path is not None and not path.startswith("/"):
            raise ValueError("scope.http_rules.path must start with '/'")
        return cls(
            rule_id=rule_id,
            host=optional_string("host", transform=str.lower),
            protocol=optional_string("protocol", transform=str.lower),
            port=port,
            method=optional_string("method", transform=str.upper),
            path=path,
            query_parameter_names=optional_names("query_parameter_names"),
            body_parameter_names=optional_names("body_parameter_names"),
            session_ref=optional_string("session_ref"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "host": self.host,
            "protocol": self.protocol,
            "port": self.port,
            "method": self.method,
            "path": self.path,
            "query_parameter_names": (
                list(self.query_parameter_names)
                if self.query_parameter_names is not None else None
            ),
            "body_parameter_names": (
                list(self.body_parameter_names)
                if self.body_parameter_names is not None else None
            ),
            "session_ref": self.session_ref,
        }
