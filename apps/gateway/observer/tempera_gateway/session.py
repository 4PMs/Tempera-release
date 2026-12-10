"""Own the complete lifecycle of one gateway observer run."""

from dataclasses import dataclass, field
from pathlib import Path
from threading import Event as ThreadEvent, Thread
from typing import Any, Mapping

from werkzeug.serving import WSGIRequestHandler, make_server

from .evidence import EvidenceStore
from .observer import load_observer
from .sequence import SequenceService
from .web import create_app


class RelayRequestHandler(WSGIRequestHandler):
    """The Gateway relays the target's response, so it must not add response headers of its own.

    http.server's send_response adds ``Server: Werkzeug/... Python/...`` and ``Date`` before the relayed headers. The Agent
    then saw two Server headers and attributed the Gateway's own software to the target (a real Run reported the target as
    disclosing Werkzeug and Python). Only the status line is written here; every header comes from the target's response.
    """

    def send_response(self, code, message=None):
        self.log_request(code)
        self.send_response_only(code, message)


@dataclass(frozen=True)
class ObserverSessionConfig:
    run_id: str
    upstream: str
    gateway_host: str
    gateway_port: int
    evidence_dir: Path
    timeout: int

    sequence_host: str
    sequence_port: int
    sequence_token: str
    gateway_control_token: str
    operator_control_token: str = ""
    observer_ref: str = "tempera_gateway.web:WebObserver"
    observer_options: Mapping[str, Any] = field(default_factory=dict)
    tls: Mapping[str, Any] = field(default_factory=dict)
    max_requests_per_second: float | None = None
    # Extra operator-approved origins this session may forward to (the primary upstream is always allowed).
    allowed_origins: tuple[str, ...] = ()
    # Keep cookies per origin for the life of the session, so a login can be followed by an authenticated request.
    session_cookies: bool = False
    # Credentials for the target, added to forwarded requests. Kept out of the printed form of the config.
    auth_headers: Mapping[str, str] = field(default_factory=dict, repr=False)
    # P5.5: optional sink for the Unified Event contract (see ``unified_event_adapter.py``).
    # ``None`` by default -- existing callers that never set this see no behavior change at all.
    unified_event_sink: Any = None


class ObserverSession:
    def __init__(self, config: ObserverSessionConfig) -> None:
        self.config = config
        self.store = EvidenceStore(config.evidence_dir, config.run_id, upstream=config.upstream)
        self._sequence: SequenceService | None = None

        self._server = None
        self._server_thread: Thread | None = None
        self._stopped = ThreadEvent()
        self._started = False

    @property
    def gateway_port(self) -> int:
        if self._server is None:
            raise RuntimeError("observer session is not started")
        return int(self._server.server_address[1])


    @property
    def sequence_port(self) -> int:
        if self._sequence is None:
            raise RuntimeError("observer session is not started")
        return self._sequence.port

    @property
    def threads_stopped(self) -> bool:
        server_stopped = self._server_thread is None or not self._server_thread.is_alive()
        sequence_stopped = self._sequence is None or not self._sequence._thread.is_alive()
        return server_stopped and sequence_stopped

    def start(self) -> "ObserverSession":
        if self._started:
            return self
        self.store.initialize()
        try:
            self._sequence = SequenceService(
                self.config.sequence_token,
                host=self.config.sequence_host,
                port=self.config.sequence_port,
            )
            self._sequence.__enter__()

            observer = load_observer(
                self.config.observer_ref,
                self.config.observer_options,
            )
            app = create_app(
                self.config.upstream,
                self.config.run_id,
                actor="agent",
                event_sink=self.store.append_event,
                observer=observer,
                timeout=self.config.timeout,
                tls=self.config.tls,

                sequence_allocator=self._sequence.allocator,
                lifecycle_sink=self.store.append_lifecycle,
                action_registry=None,
                enforce_policy=False,
                expose_goal_state=False,
                gateway_control_token=self.config.gateway_control_token,
                operator_control_token=self.config.operator_control_token,
                max_requests_per_second=self.config.max_requests_per_second,
                inject_headers=self.config.auth_headers or None,
                unified_event_sink=self.config.unified_event_sink,
                allowed_origins=self.config.allowed_origins,
                session_cookies=self.config.session_cookies,
            )
            self._server = make_server(
                self.config.gateway_host,
                self.config.gateway_port,
                app,
                threaded=True,
                request_handler=RelayRequestHandler,
            )
            self._server_thread = Thread(target=self._server.serve_forever, daemon=True)
            self._server_thread.start()
            self._started = True
            self.store.write_status(
                "running",
                gateway_port=self.gateway_port,
                sequence_port=self.sequence_port,
            )
            return self
        except Exception:
            self._close_resources(finalize=False)
            self.store.write_status("failed")
            raise

    def wait(self) -> None:
        self._stopped.wait()

    def close(self) -> None:
        if self._stopped.is_set():
            return
        self._stopped.set()
        self._close_resources(finalize=self._started)
        self._started = False

    def _close_resources(self, *, finalize: bool) -> None:
        if self._server is not None:
            if self._server_thread is not None and self._server_thread.is_alive():
                self._server.shutdown()
                self._server_thread.join(timeout=5)
            self._server.server_close()

        if self._sequence is not None:
            self._sequence.__exit__(None, None, None)
        if finalize:
            self.store.finalize()

    def __enter__(self) -> "ObserverSession":
        return self.start()

    def __exit__(self, *_args: object) -> None:
        self.close()

