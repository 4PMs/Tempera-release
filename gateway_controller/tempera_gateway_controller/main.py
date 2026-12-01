from __future__ import annotations

import argparse
import os
from pathlib import Path

import uvicorn

from .app import create_app
from .auth_profiles import AuthProfileStore
from .capture import DisabledCaptureAdapter, DumpcapAdapter
from .config import load_config
from .observer import SubprocessObserverAdapter
from .service import GatewayController
from .sources import JsonLogSource
from .store import SessionStore

DEFAULT_CONFIG = Path("/etc/tempera-gateway-controller/controller.yaml")


def build_controller(config_path: Path):
    config = load_config(config_path)
    observer = SubprocessObserverAdapter(
        command=list(config.observer_command), config_path=config.observer_config_path,
        evidence_root=config.evidence_root,
        public_gateway_url=config.observer_public_gateway_url,
        slots=config.observer_slots,
    )
    controller = GatewayController(
        store=SessionStore(config.state_db), evidence_root=config.evidence_root,
        observer=observer,
        capture=(DisabledCaptureAdapter() if os.environ.get("TEMPERA_GATEWAY_CAPTURE_DISABLED") == "1"
                 else DumpcapAdapter(config.dumpcap_executable)),
        sources={name: JsonLogSource(name, path) for name, path in config.sources.items()},
        allowed_interfaces=set(config.interfaces), allowed_bpf=set(config.bpf),
        max_active_sessions=config.max_active_sessions,
        auth_profiles=AuthProfileStore(config.state_db.parent / "auth-profiles.json"),
    )
    controller.reconcile()
    return config, controller


def run() -> None:
    parser = argparse.ArgumentParser(description="Tempera Gateway Controller Wrapper")
    parser.add_argument(
        "--config", type=Path,
        default=Path(os.environ.get("TEMPERA_GATEWAY_CONTROLLER_CONFIG", DEFAULT_CONFIG)),
    )
    args = parser.parse_args()
    config, controller = build_controller(args.config)
    app = create_app(controller, default_interface=config.default_interface,
                     default_bpf=config.default_bpf)
    uvicorn.run(app, host=config.bind_host, port=config.bind_port)


if __name__ == "__main__":
    run()

