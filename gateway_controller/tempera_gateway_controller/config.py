from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os
from typing import Any
from dataclasses import field

import yaml


@dataclass(frozen=True)
class ControllerConfig:
    bind_host: str
    bind_port: int
    state_db: Path
    evidence_root: Path
    max_active_sessions: int
    observer_command: tuple[str, ...]
    observer_config_path: Path
    observer_public_gateway_url: str | None
    dumpcap_executable: str
    interfaces: frozenset[str]
    bpf: frozenset[str]
    default_interface: str
    default_bpf: str
    sources: dict[str, Path]
    observer_slots: list[dict[str, Any]] = field(default_factory=list)


def _resolve(base: Path, value: Any) -> Path:
    path = Path(str(value))
    return path.resolve() if path.is_absolute() else (base / path).resolve()


def load_config(path: Path) -> ControllerConfig:
    path = Path(path).resolve()
    document = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    base = path.parent
    bind = document.get("bind") or {}
    observer = document.get("observer") or {}
    dumpcap = document.get("dumpcap") or {}
    raw_sources = document.get("sources") or {}
    command = tuple(str(item) for item in (observer.get("command") or []))
    public_gateway_url = str(observer.get("public_gateway_url") or "").strip() or None
    interfaces = frozenset(str(item) for item in (dumpcap.get("interfaces") or []))
    filters = frozenset(str(item) for item in (dumpcap.get("bpf") or []))
    required_sources = {"suricata", "caddy", "coraza"}
    if not command:
        raise ValueError("observer.command is required")
    if not interfaces or not filters:
        raise ValueError("dumpcap.interfaces and dumpcap.bpf allowlists are required")
    local_capture_only = os.name == "nt" and document.get("sources") == {}
    if not local_capture_only and set(raw_sources) != required_sources:
        raise ValueError("sources must explicitly configure suricata, caddy, and coraza")
    host = str(bind.get("host", "127.0.0.1"))
    if host == "0.0.0.0":
        raise ValueError("wildcard bind is not allowed")
    port = int(bind.get("port", 18080))
    if not 0 < port < 65536:
        raise ValueError("invalid bind port")
    slots = observer.get("slots") or []
    max_sessions = int(document.get("max_active_sessions", 1))
    if not 1 <= max_sessions <= 8:
        raise ValueError("max_active_sessions must be between 1 and 8")
    if max_sessions > 1 and len(slots) < max_sessions:
        raise ValueError("parallel sessions require a distinct observer slot for every session")
    for key in ("gateway_port", "sequence_port", "public_gateway_url"):
        values = [slot.get(key) for slot in slots]
        if len(set(values)) != len(values):
            raise ValueError(f"observer slots require unique {key}")
        for value in values:
            if key.endswith("_port") and (type(value) is not int or not 1 <= value <= 65535):
                raise ValueError(f"invalid observer slot {key}")
            if key == "public_gateway_url" and not str(value).startswith(("http://", "https://")):
                raise ValueError("observer slots require an http(s) public_gateway_url")
    ports = [slot[key] for slot in slots for key in ("gateway_port", "sequence_port")]
    if len(ports) != len(set(ports)):
        raise ValueError("observer slot listener ports must not overlap")
    return ControllerConfig(
        bind_host=host,
        bind_port=port,
        state_db=_resolve(base, document.get("state_db", "/var/lib/tempera-gateway-controller/state.db")),
        evidence_root=_resolve(base, document.get("evidence_root", "/evidence/tempera/runs")),
        max_active_sessions=max_sessions,
        observer_slots=slots,
        observer_command=command,
        observer_config_path=_resolve(base, observer["config_path"]),
        observer_public_gateway_url=public_gateway_url,
        dumpcap_executable=str(dumpcap.get("executable", "/usr/bin/dumpcap")),
        interfaces=interfaces,
        bpf=filters,
        default_interface=str(dumpcap.get("default_interface") or sorted(interfaces)[0]),
        default_bpf=str(dumpcap.get("default_bpf") or sorted(filters)[0]),
        sources={name: _resolve(base, value) for name, value in raw_sources.items()},
    )

