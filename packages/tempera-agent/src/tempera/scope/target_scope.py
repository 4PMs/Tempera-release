from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

_DEFAULT_PORTS = {"http": 80, "https": 443}
_LEGACY_SCOPE_FIELDS = (
    "allowed_hosts",
    "allowed_protocols",
    "allowed_ports",
)


@dataclass(frozen=True)
class TargetScope:
    """HTTP authority derived from the single configured target URL."""

    host: str
    protocol: str
    port: int


def derive_target_scope(target_url: str) -> TargetScope:
    if not isinstance(target_url, str) or not target_url:
        raise ValueError("target.url must be a non-empty string")
    parsed = urlparse(target_url)
    if parsed.scheme not in _DEFAULT_PORTS or not parsed.hostname:
        raise ValueError("target.url must be an http:// or https:// URL")
    try:
        port = parsed.port or _DEFAULT_PORTS[parsed.scheme]
    except ValueError as exc:
        raise ValueError(f"invalid target.url port: {exc}") from exc
    return TargetScope(
        host=parsed.hostname.lower(),
        protocol=parsed.scheme.lower(),
        port=port,
    )


def validate_legacy_http_scope(scope: dict[str, Any], target: TargetScope) -> None:
    """Validate explicit local multi-service scope while requiring the target authority."""

    present = [field for field in _LEGACY_SCOPE_FIELDS if field in scope]
    if not present:
        return
    if len(present) != len(_LEGACY_SCOPE_FIELDS):
        raise ValueError(
            "scope.allowed_hosts, scope.allowed_protocols, and scope.allowed_ports "
            "must be omitted together; target.url is the single authority"
        )

    expected_types = {
        "allowed_hosts": str,
        "allowed_protocols": str,
        "allowed_ports": int,
    }
    for field, expected_type in expected_types.items():
        values = scope[field]
        if (
            not isinstance(values, list)
            or not values
            or any(
                isinstance(value, bool) or not isinstance(value, expected_type)
                for value in values
            )
        ):
            raise ValueError(
                f"scope.{field} must be a non-empty list of "
                f"{expected_type.__name__} values"
            )

    hosts = {host.lower() for host in scope["allowed_hosts"]}
    protocols = {protocol.lower() for protocol in scope["allowed_protocols"]}
    ports = set(scope["allowed_ports"])
    if (
        target.host not in hosts
        or target.protocol not in protocols
        or target.port not in ports
    ):
        raise ValueError(
            "scope must include target.url authority; "
            "additional explicitly listed local services are allowed"
        )
