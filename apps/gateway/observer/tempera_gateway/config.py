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


def _port(value: object, name: str) -> int:
    port = int(value)
    if not 0 < port < 65536:
        raise ValueError(f"invalid {name}: {port}")
    return port


def _required_token(section: Mapping, environ: Mapping[str, str]) -> str:
    token_env = str(section["token_env"])
    token = environ.get(token_env)
    if not token:
        raise ValueError(f"observer token is missing: set {token_env}")
    return token


def load_gateway_config(
    path: Path,
    environ: Mapping[str, str] | None = None,
) -> GatewayConfig:
    document = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    environment = os.environ if environ is None else environ
    gateway = document.get("gateway") or {}
    target = document.get("target") or {}
    observers = document.get("observers") or {}
    sequence = observers.get("sequence") or {}
    evidence = document.get("evidence") or {}
    observer = document.get("observer") or {}

    upstream = str(target.get("upstream") or "").strip() or None
    advertise_host = str(sequence.get("advertise_host", "")).strip()
    if not advertise_host:
        raise ValueError("observers.sequence.advertise_host is required")
    observer_ref = str(observer.get("plugin", "tempera_gateway.web:WebObserver")).strip()
    if not observer_ref:
        raise ValueError("target.observer.plugin must not be empty")
    observer_options = observer.get("options") or {}
    if not isinstance(observer_options, Mapping):
        raise ValueError("target.observer.options must be a mapping")
    tls = gateway.get("tls") or {}
    if not isinstance(tls, Mapping):
        raise ValueError("gateway.tls must be a mapping")

    return GatewayConfig(
        upstream=upstream,
        gateway_host=str(gateway.get("host", "0.0.0.0")),
        gateway_port=_port(gateway.get("port", 8080), "gateway port"),
        timeout=int(gateway.get("timeout", 20)),
        evidence_dir=Path(str(evidence.get("directory", "/evidence/tempera/runs"))),
        sequence_host=str(sequence.get("bind_host", "0.0.0.0")),
        sequence_port=_port(sequence.get("port", 8766), "sequence observer port"),
        sequence_token=_required_token(sequence, environment),
        gateway_control_token=(environment.get("TEMPERA_GATEWAY_CONTROL_TOKEN") or "").strip()
        or (_ for _ in ()).throw(ValueError(
            "gateway control token is missing: set TEMPERA_GATEWAY_CONTROL_TOKEN"
        )),
        sequence_advertise_host=advertise_host,
        observer_ref=observer_ref,
        observer_options=dict(observer_options),
        tls=dict(tls),
    )

