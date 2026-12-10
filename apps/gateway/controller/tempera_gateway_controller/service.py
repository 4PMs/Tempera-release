from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import secrets
import shutil
import threading
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from .auth_profiles import NAME as PROFILE_NAME, AuthProfileStore, ProfileError
from .store import SessionStore, canonical
from .sources import JsonLogSource

RUN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")


class ConflictError(RuntimeError):
    pass


class ActiveSessionLimit(RuntimeError):
    pass


class GatewayController:
    def __init__(self, *, store: SessionStore, evidence_root: Path, observer: Any,
                 capture: Any, allowed_interfaces: set[str], allowed_bpf: set[str],
                 max_active_sessions: int = 1, sources: dict[str, Any] | None = None,
                 auth_profiles: AuthProfileStore | None = None):
        self.auth_profiles = auth_profiles
        self.store = store
        self.evidence_root = Path(evidence_root)
        self.observer = observer
        self.capture = capture
        self.sources = dict(sources or {})
        self.allowed_interfaces = allowed_interfaces
        self.allowed_bpf = allowed_bpf
        self.max_active_sessions = max_active_sessions
        self._runtime_tokens: dict[str, tuple[str, str]] = {}
        self._operator_tokens: dict[str, str] = {}
        self._lock = threading.RLock()

    @classmethod
    def for_test(cls, *, state_db: Path, evidence_root: Path, **kwargs: Any) -> "GatewayController":
        return cls(store=SessionStore(state_db), evidence_root=evidence_root, **kwargs)

    def _validate(self, request: dict[str, Any]) -> dict[str, Any]:
        normalized = dict(request)
        run_id = str(normalized.get("run_id") or "")
        if not RUN_ID.fullmatch(run_id):
            raise ValueError("invalid run_id")
        upstream = str(normalized.get("upstream") or "")
        if not upstream.startswith(("http://", "https://")):
            raise ValueError("upstream must be http or https")
        profile = normalized.get("auth_profile")
        if profile is not None and not PROFILE_NAME.fullmatch(str(profile)):
            raise ValueError("invalid auth_profile")
        allowed_origins = normalized.get("allowed_origins")
        if allowed_origins is not None:
            if not isinstance(allowed_origins, list) or len(allowed_origins) > 8:
                raise ValueError("allowed_origins must be a list of at most 8 origins")
            checked: list[str] = []
            for origin in allowed_origins:
                if not isinstance(origin, str):
                    raise ValueError("allowed_origins entries must be strings")
                parts = urlsplit(origin)
                host = parts.hostname or ""
                if (parts.scheme not in {"http", "https"} or not host
                        or parts.username is not None or parts.password is not None
                        or parts.path not in ("", "/") or parts.query or parts.fragment
                        or "%" in host):
                    raise ValueError("allowed origin must be a bare http(s) origin")
                checked.append(urlunsplit((parts.scheme, parts.netloc, "", "", "")))
            normalized["allowed_origins"] = checked
        if "session_cookies" in normalized and not isinstance(normalized["session_cookies"], bool):
            raise ValueError("session_cookies must be a boolean")
        interface = str(normalized.get("interface") or "")
        bpf = str(normalized.get("bpf") or "")
        if normalized.get("target_mode") == "custom":
            upstream_url = urlsplit(upstream)
            host = upstream_url.hostname or ""
            if (
                upstream_url.scheme not in {"http", "https"}
                or not host
                or upstream_url.username
                or upstream_url.password
                or "%" in host
            ):
                raise ValueError("custom upstream must be an http(s) URL with a literal IP")
            try:
                target_ip = ipaddress.ip_address(host)
                port = upstream_url.port or (443 if upstream_url.scheme == "https" else 80)
            except ValueError as exc:
                raise ValueError("custom upstream must use a literal IP address and valid port") from exc
            if any((target_ip.is_loopback, target_ip.is_link_local, target_ip.is_multicast, target_ip.is_unspecified)):
                raise ValueError("custom upstream IP is not allowed")
            if not 1 <= port <= 65535:
                raise ValueError("custom upstream port is out of range")
            # Capture the declared TCP port, not only the declared IP: retaining
            # other destinations on that port lets the evidence expose IP drift.
            # The fixed-form filter is generated from a validated integer port.
            bpf = f"tcp port {port}"
            normalized["bpf"] = bpf
        if interface not in self.allowed_interfaces:
            raise ValueError("interface is not allowed")
        if normalized.get("target_mode") != "custom" and bpf not in self.allowed_bpf:
            raise ValueError("BPF is not allowed")
        for key in ("artifact_path", "path"):
            if key in normalized:
                candidate = Path(str(normalized[key]))
                if candidate.is_absolute() or ".." in candidate.parts:
                    raise ValueError("path traversal is not allowed")
        return normalized

    def create_session(self, request: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            return self._create_session(request)

    def _create_session(self, request: dict[str, Any]) -> dict[str, Any]:
        request = self._validate(request)
        run_id = request["run_id"]
        existing = self.store.get(run_id)
        request_hash = hashlib.sha256(canonical(request).encode()).hexdigest()
        if existing:
            if existing["request_hash"] != request_hash:
                raise ConflictError("run_id already exists with a different request")
            tokens = self._runtime_tokens.get(run_id)
            if tokens is None:
                raise ConflictError("session recovered without recoverable run-scoped tokens")
            response = json.loads(json.dumps(existing["response"]))
            response["sequence_observer"]["token"] = tokens[0]
            response["gateway_control_token"] = tokens[1]
            return response
        if self.store.active_count() >= self.max_active_sessions:
            raise ActiveSessionLimit("active session limit reached")
        sequence_token = secrets.token_urlsafe(32)
        gateway_control_token = secrets.token_urlsafe(32)
        fingerprints = {
            "sequence": hashlib.sha256(sequence_token.encode()).hexdigest()[:16],
            "gateway_control": hashlib.sha256(gateway_control_token.encode()).hexdigest()[:16],
        }
        # The profile is looked up before anything is recorded or started: an unknown name is refused, and only the name is ever stored.
        auth_headers: dict[str, str] | None = None
        if request.get("auth_profile"):
            if self.auth_profiles is None:
                raise ValueError("auth profiles are not configured")
            try:
                auth_headers = self.auth_profiles.headers(str(request["auth_profile"]))
            except ProfileError as exc:
                raise ValueError(str(exc)) from exc
        self.store.insert(run_id, request, fingerprints)
        run_dir = self.evidence_root / run_id
        cursors: dict[str, Any] = {}
        observer_result: dict[str, Any] | None = None
        try:
            self.evidence_root.mkdir(parents=True, exist_ok=True)
            if run_dir.exists():
                raise FileExistsError(f"evidence directory already exists: {run_dir}")
            cursors = {name: source.cursor() for name, source in self.sources.items()}
            observer_result = self.observer.start(
                request,
                sequence_token=sequence_token,
                gateway_control_token=gateway_control_token,
                **({"auth_headers": auth_headers} if auth_headers else {}),
            )
            capture_path = run_dir / "traffic.pcapng"
            capture_filter = request["bpf"]
            if (observer_result.get("ownership") or {}).get("slot_index") is not None:
                public = urlsplit(observer_result["gateway_url"])
                public_port = public.port or (443 if public.scheme == "https" else 80)
                capture_filter = f"tcp port {public_port}"
                for name, source in self.sources.items():
                    if name == "coraza" and isinstance(source, JsonLogSource):
                        scoped = self._coraza_source(source, public_port)
                        cursors[name] = scoped.cursor()
            capture = self.capture.start(run_id, capture_path, request["interface"], capture_filter)
        except Exception as exc:
            warnings = [f"startup failed: {exc}"]
            if observer_result is not None:
                try:
                    cleanup = self.observer.finalize({"observer": observer_result.get("ownership")})
                    if cleanup.get("warning"):
                        warnings.append(str(cleanup["warning"]))
                except Exception as cleanup_exc:
                    warnings.append(f"observer cleanup failed: {cleanup_exc}")
            self.store.update(run_id, state="failed", warnings=warnings, cursors=cursors)
            raise
        response = {
            "run_id": run_id,
            "gateway_url": observer_result["gateway_url"],
            "sequence_observer": {**observer_result["sequence_observer"], "token": sequence_token},
            "gateway_control_token": gateway_control_token,
        }
        persisted = {
            **response,
            "sequence_observer": {**response["sequence_observer"], "token": "[ephemeral]"},
            "gateway_control_token": "[ephemeral]",
        }
        self._runtime_tokens[run_id] = (sequence_token, gateway_control_token)
        operator_token = observer_result.get("operator_control_token")
        if isinstance(operator_token, str) and operator_token:
            self._operator_tokens[run_id] = operator_token
        self.store.update(run_id, state="running", response=persisted,
                          observer=observer_result.get("ownership"), capture=capture, cursors=cursors)
        return response

    def block_path(self, run_id: str, path: str) -> dict[str, Any]:
        if not RUN_ID.fullmatch(run_id):
            raise ValueError("invalid run_id")
        session = self.store.get(run_id)
        if session is None:
            raise KeyError(run_id)
        if session["state"] != "running":
            raise ConflictError("observer session is not running")
        token = self._operator_tokens.get(run_id)
        gateway_url = (session.get("response") or {}).get("gateway_url")
        if not token or not gateway_url:
            raise ConflictError("live operator control is unavailable")
        payload = json.dumps({"path": path}).encode("utf-8")
        request = Request(
            f"{str(gateway_url).rstrip('/')}/__tempera_gateway_control__/blocked-paths",
            data=payload,
            headers={"Content-Type": "application/json", "X-Tempera-Operator-Control": token},
            method="POST",
        )
        try:
            with urlopen(request, timeout=5) as response:
                return json.loads(response.read())
        except HTTPError as exc:
            raise ConflictError("gateway rejected the block rule") from exc
        except (URLError, TimeoutError, ValueError) as exc:
            raise ConflictError("gateway operator control is unavailable") from exc

    def get_session(self, run_id: str) -> dict[str, Any]:
        if not RUN_ID.fullmatch(run_id):
            raise ValueError("invalid run_id")
        session = self.store.get(run_id)
        if session is None:
            raise KeyError(run_id)
        result = {"run_id": run_id, "state": session["state"],
                  "warnings": session.get("warnings") or [],
                  "partial": bool((session.get("result") or {}).get("partial")),
                  "created_at": session["created_at"], "updated_at": session["updated_at"]}
        if session.get("result"):
            result["result"] = session["result"]
        return result

    def finalize_session(self, run_id: str) -> dict[str, Any]:
        with self._lock:
            return self._finalize_session(run_id)

    def delete_invalid_evidence(self, run_id: str) -> dict[str, Any]:
        if not RUN_ID.fullmatch(run_id):
            raise ValueError("invalid run_id")
        with self._lock:
            session = self.store.get(run_id)
            if session and session.get("state") in {"starting", "running", "finalizing"}:
                raise ConflictError("active observer session cannot be deleted")
            root = self.evidence_root.resolve()
            run_dir = (self.evidence_root / run_id).resolve()
            if root not in run_dir.parents:
                raise ValueError("invalid evidence path")
            existed = run_dir.is_dir()
            if existed:
                shutil.rmtree(run_dir)
            if session:
                self.store.delete(run_id)
            return {"run_id": run_id, "evidence_deleted": existed}

    def _finalize_session(self, run_id: str) -> dict[str, Any]:
        if not RUN_ID.fullmatch(run_id):
            raise ValueError("invalid run_id")
        session = self.store.get(run_id)
        if session is None:
            raise KeyError(run_id)
        if session.get("result") is not None:
            return session["result"]
        self.store.update(run_id, state="finalizing")
        warnings = list(session.get("warnings") or [])
        partial = False
        try:
            observer_meta = self.observer.finalize(session)
            if observer_meta.get("warning"):
                warnings.append(str(observer_meta["warning"]))
                partial = True
        except Exception as exc:
            observer_meta = {"exit_code": None}
            warnings.append(f"observer finalize failed: {exc}")
            partial = True
        run_dir = self.evidence_root / run_id
        capture_path = run_dir / "traffic.pcapng"
        try:
            capture_meta = self.capture.stop(session.get("capture") or {}, capture_path)
            if capture_meta.get("warning") or not capture_meta.get("exists"):
                warnings.append(str(capture_meta.get("warning") or "capture file missing"))
                partial = True
        except Exception as exc:
            capture_meta = {"path": str(capture_path), "exists": False, "bytes": 0,
                            "exit_code": None}
            warnings.append(f"dumpcap stop failed: {exc}")
            partial = True
        observer_files = [
            run_dir / name
            for name in ("config.json", "events.jsonl", "lifecycle.jsonl", "status.json")
            if (run_dir / name).is_file()
        ]
        observer_records = 0
        for path in observer_files:
            if path.suffix == ".jsonl":
                observer_records += sum(
                    1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
                )
            else:
                observer_records += 1
        source_results: dict[str, Any] = {
            "observer": {
                "path": str(run_dir),
                "records": observer_records,
                "bytes": sum(path.stat().st_size for path in observer_files),
                "artifacts": [path.name for path in observer_files],
                "warnings": [],
                "partial": False,
            }
        }
        for name, source in self.sources.items():
            filters = {}
            if (session.get("observer") or {}).get("slot_index") is not None and isinstance(source, JsonLogSource):
                public = urlsplit(session["response"]["gateway_url"])
                public_port = public.port or (443 if public.scheme == "https" else 80)
                if name == "coraza":
                    source = self._coraza_source(source, public_port)
                else:
                    filters["gateway_port"] = public_port
            destination = run_dir / name / source.path.name
            source_result = source.extract((session.get("cursors") or {}).get(name, {}), destination, **filters)
            source_results[name] = source_result
            warnings.extend(source_result.get("warnings") or [])
            partial = partial or bool(source_result.get("partial"))
        manifest = self._manifest(run_dir)
        result = {"run_id": run_id, "status": "partial" if partial else "finalized",
                  "artifact_path": str(run_dir), "observer": observer_meta,
                  "capture": capture_meta, "sources": source_results,
                  "warnings": warnings, "partial": partial, "manifest": manifest}
        (run_dir / "manifest.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        self._runtime_tokens.pop(run_id, None)
        self._operator_tokens.pop(run_id, None)
        self.store.update(run_id, state=result["status"], result=result, warnings=warnings)
        return result

    @staticmethod
    def _coraza_source(source: JsonLogSource, port: int) -> JsonLogSource:
        path = source.path
        return JsonLogSource(source.name, path.with_name(f"{path.stem}-{port}{path.suffix}"))

    @staticmethod
    def _manifest(run_dir: Path) -> dict[str, Any]:
        files: list[dict[str, Any]] = []
        for path in sorted(run_dir.rglob("*")):
            if path.is_file() and path.name != "manifest.json":
                data = path.read_bytes()
                files.append({"path": path.relative_to(run_dir).as_posix(), "bytes": len(data),
                              "sha256": hashlib.sha256(data).hexdigest()})
        digest = hashlib.sha256(canonical(files).encode()).hexdigest()
        return {"algorithm": "sha256", "sha256": digest, "file_count": len(files),
                "files": files}

    def reconcile(self) -> list[dict[str, Any]]:
        results = []
        for session in self.store.active():
            warnings = list(session.get("warnings") or [])
            for adapter, ownership in ((self.observer, session.get("observer") or {}),
                                       (self.capture, session.get("capture") or {})):
                if hasattr(adapter, "reconcile"):
                    reconciled = adapter.reconcile(ownership)
                    if reconciled.get("warning"):
                        warnings.append(str(reconciled["warning"]))
            warnings.append("run-scoped tokens are not recoverable after restart")
            result = {"run_id": session["run_id"], "status": "invalid", "partial": True,
                      "warnings": warnings}
            self.store.update(session["run_id"], state="invalid", result=result, warnings=warnings)
            results.append({"run_id": session["run_id"], "state": "invalid"})
        return results

    def health(self) -> dict[str, Any]:
        components = {"observer": self.observer.health(), "dumpcap": self.capture.health(),
                      **{name: source.health() for name, source in self.sources.items()}}
        return {"ready": all(item.get("ready") is True for item in components.values()),
                **components}

