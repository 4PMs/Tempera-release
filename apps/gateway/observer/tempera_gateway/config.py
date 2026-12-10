"""Gateway deployment configuration."""

from dataclasses import dataclass
import os
from pathlib import Path
from typing import Any, Mapping

import yaml


@dataclass(frozen=True)
class GatewayConfig:
    upstream: str | None
    gateway_host: str
    gateway_port: int
    timeout: int
    evidence_dir: Path
    sequence_host: str
    sequence_port: int
    sequence_token: str
    gateway_control_token: str
    sequence_advertise_host: str
    observer_ref: str
    observer_options: Mapping[str, Any]
    tls: Mapping[str, Any]


def _mapping(value: object, name: str) -> Mapping:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise ValueError(f"{name} must be a mapping")
    return value


def _port(value: object, name: str) -> int:
    try:
        port = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid {name}: {value!r}") from exc
    if not 0 < port < 65536:
        raise ValueError(f"invalid {name}: {port}")
    return port


def _positive_seconds(value: object, name: str) -> int:
    try:
        seconds = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid {name}: {value!r}") from exc
    if seconds <= 0:
        raise ValueError(f"invalid {name}: {seconds} (must be a positive integer)")
    return seconds


def _required_token(section: Mapping, environ: Mapping[str, str]) -> str:
    token_env = section.get("token_env")
    if not isinstance(token_env, str) or not token_env.strip():
        raise ValueError("observers.sequence.token_env is required")
    token = environ.get(token_env)
    if not token:
        raise ValueError(f"observer token is missing: set {token_env}")
    return token


def load_gateway_config(
    path: Path,
    environ: Mapping[str, str] | None = None,
) -> GatewayConfig:
    path = Path(path)
    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValueError(f"{path}: invalid YAML: {exc}") from exc
    if document is None:
        document = {}
    if not isinstance(document, dict):
        raise ValueError(f"{path}: top-level YAML must be a mapping")

    environment = os.environ if environ is None else environ
    gateway = _mapping(document.get("gateway"), "gateway")
    target = _mapping(document.get("target"), "target")
    observers = _mapping(document.get("observers"), "observers")
    sequence = _mapping(observers.get("sequence"), "observers.sequence")
    evidence = _mapping(document.get("evidence"), "evidence")
    observer = _mapping(document.get("observer"), "observer")

    upstream = str(target.get("upstream") or "").strip() or None
    advertise_host = str(sequence.get("advertise_host", "")).strip()
    if not advertise_host:
        raise ValueError("observers.sequence.advertise_host is required")
    observer_ref = str(observer.get("plugin", "tempera_gateway.web:WebObserver")).strip()
    if not observer_ref:
        raise ValueError("target.observer.plugin must not be empty")
    observer_options = _mapping(observer.get("options"), "target.observer.options")
    tls = _mapping(gateway.get("tls"), "gateway.tls")

    sequence_token = _required_token(sequence, environment)
    gateway_control_token = (environment.get("TEMPERA_GATEWAY_CONTROL_TOKEN") or "").strip()
    if not gateway_control_token:
        raise ValueError(
            "gateway control token is missing: set TEMPERA_GATEWAY_CONTROL_TOKEN"
        )

    return GatewayConfig(
        upstream=upstream,
        gateway_host=str(gateway.get("host", "0.0.0.0")),
        gateway_port=_port(gateway.get("port", 8080), "gateway port"),
        timeout=_positive_seconds(gateway.get("timeout", 20), "gateway.timeout"),
        evidence_dir=Path(str(evidence.get("directory", "/evidence/tempera/runs"))),
        sequence_host=str(sequence.get("bind_host", "0.0.0.0")),
        sequence_port=_port(sequence.get("port", 8766), "sequence observer port"),
        sequence_token=sequence_token,
        gateway_control_token=gateway_control_token,
        sequence_advertise_host=advertise_host,
        observer_ref=observer_ref,
        observer_options=dict(observer_options),
        tls=dict(tls),
    )
