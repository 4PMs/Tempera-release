"""CLI for the gateway-resident observer service."""

import argparse
from dataclasses import replace
import json
import os
from pathlib import Path
import signal
import sys
from threading import Event, Thread

from dotenv import load_dotenv

from .config import load_gateway_config
from .session import ObserverSession, ObserverSessionConfig


PACKAGE_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = PACKAGE_ROOT / "config" / "gateway.yaml"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Tempera gateway observer service")
    subparsers = parser.add_subparsers(dest="command", required=True)
    serve = subparsers.add_parser("serve", help="Run one observer session")
    serve.add_argument("--run", required=True)
    serve.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    serve.add_argument("--upstream")
    serve.add_argument("--gateway-host")
    serve.add_argument("--gateway-port", type=int)
    serve.add_argument("--sequence-port", type=int, choices=range(1, 65536), metavar="PORT")
    serve.add_argument("--evidence-dir", type=Path)
    serve.add_argument("--observer", help="Observer plugin as module:attribute")
    serve.add_argument("--timeout", type=int)
    serve.add_argument("--max-requests-per-second", type=float, help="Space requests to the target at least this far apart")
    serve.add_argument("--allowed-origin", action="append", default=[],
                       help="Extra operator-approved origin (scheme://host:port) this session may forward to")
    serve.add_argument("--session-cookies", action="store_true",
                       help="Keep cookies per origin for the session (login followed by an authenticated request)")
    seal = subparsers.add_parser("seal", help="Seal a finished observer session into a run-scoped export with a manifest")
    seal.add_argument("--evidence-dir", type=Path, required=True, help="the session's own evidence directory (events.jsonl, status.json)")
    seal.add_argument("--out", type=Path, required=True, help="export directory to create; an existing one is never overwritten")
    seal.add_argument("--allow-open-session", action="store_true", help="seal a session that did not stop cleanly; written into the manifest")
    return parser.parse_args()


def _auth_headers_from_environment() -> dict[str, str]:
    """The credentials for this session, handed over in the environment (not on the command line, where any process could read them) and then forgotten."""
    raw = os.environ.pop("TEMPERA_AUTH_HEADERS", "")
    if not raw:
        return {}
    try:
        headers = json.loads(raw)
    except ValueError as exc:
        raise SystemExit("TEMPERA_AUTH_HEADERS is not valid JSON") from exc
    if not isinstance(headers, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in headers.items()):
        raise SystemExit("TEMPERA_AUTH_HEADERS must be an object of strings")
    return headers


def serve(args: argparse.Namespace) -> None:
    load_dotenv(PACKAGE_ROOT / ".env", override=False)
    config = load_gateway_config(args.config)
    observer_overridden = bool(args.observer)
    config = replace(
        config,
        upstream=args.upstream or config.upstream,
        gateway_host=args.gateway_host or config.gateway_host,
        gateway_port=(args.gateway_port if args.gateway_port is not None else config.gateway_port),
        sequence_port=(getattr(args, "sequence_port", None) or config.sequence_port),
        evidence_dir=args.evidence_dir or config.evidence_dir,
        observer_ref=args.observer or config.observer_ref,
        observer_options={} if observer_overridden else config.observer_options,
        timeout=args.timeout or config.timeout,
    )
    if not config.upstream:
        raise SystemExit("target upstream is required: pass --upstream or configure target.upstream")
    session = ObserverSession(ObserverSessionConfig(
        run_id=args.run,
        upstream=config.upstream,
        gateway_host=config.gateway_host,
        gateway_port=config.gateway_port,
        evidence_dir=config.evidence_dir,
        timeout=config.timeout,

        sequence_host=config.sequence_host,
        sequence_port=config.sequence_port,
        sequence_token=config.sequence_token,
        gateway_control_token=config.gateway_control_token,
        operator_control_token=os.environ.pop("TEMPERA_OPERATOR_CONTROL_TOKEN", ""),
        observer_ref=config.observer_ref,
        observer_options=config.observer_options,
        tls=config.tls,
        max_requests_per_second=args.max_requests_per_second,
        allowed_origins=tuple(args.allowed_origin or ()),
        session_cookies=bool(args.session_cookies),
        auth_headers=_auth_headers_from_environment(),
    ))
    stop = Event()
    if os.environ.pop("TEMPERA_OBSERVER_STOP_ON_EOF", "") == "1":
        def wait_for_controller() -> None:
            sys.stdin.buffer.read(1)
            stop.set()

        Thread(target=wait_for_controller, daemon=True).start()

    def request_stop(_signum=None, _frame=None) -> None:
        stop.set()

    shutdown_signals = [signal.SIGINT, signal.SIGTERM]
    if hasattr(signal, "SIGBREAK"):
        shutdown_signals.append(signal.SIGBREAK)
    for shutdown_signal in shutdown_signals:
        signal.signal(shutdown_signal, request_stop)
    try:
        session.start()
        print(json.dumps({
            "run_id": args.run,
            "gateway": f"http://{config.gateway_host}:{session.gateway_port}",

            "sequence_observer": (
                f"{config.sequence_advertise_host}:{session.sequence_port}/tcp"
            ),
            "evidence": str(session.store.run_dir),
        }, ensure_ascii=False), flush=True)
        while not stop.wait(timeout=0.5):
            pass
    finally:
        session.close()


def main() -> None:
    args = parse_args()
    if args.command == "serve":
        serve(args)
    elif args.command == "seal":
        from .seal import SealError, seal_export

        try:
            manifest = seal_export(args.evidence_dir, args.out, allow_open_session=args.allow_open_session)
        except SealError as exc:
            raise SystemExit(f"seal refused: {exc}") from exc
        print(json.dumps({"run_id": manifest["run_id"], "events": manifest["event_count"], "export": str(args.out)}, ensure_ascii=False))


if __name__ == "__main__":
    main()

