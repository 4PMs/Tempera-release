from __future__ import annotations

import json
import os
import queue
import secrets
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Any


class ProcessLauncher:
    def __init__(self):
        self._processes: dict[str, subprocess.Popen[str]] = {}

    def executable_ready(self, executable: str) -> tuple[bool, str]:
        resolved = shutil.which(executable) if not Path(executable).is_absolute() else executable
        ready = bool(resolved and os.access(resolved, os.X_OK))
        return ready, str(resolved or "executable not found")

    def start_json_process(self, argv: list[str], env: dict[str, str], timeout: float) -> dict[str, Any]:
        process = subprocess.Popen(
            argv, env=env, stdin=subprocess.PIPE if os.name == "nt" else subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, shell=False, bufsize=1,
        )
        lines: queue.Queue[str] = queue.Queue(maxsize=1)

        def read_startup() -> None:
            assert process.stdout is not None
            lines.put(process.stdout.readline())

        threading.Thread(target=read_startup, daemon=True).start()
        try:
            line = lines.get(timeout=timeout)
        except queue.Empty as exc:
            self._terminate_failed_start(process)
            raise RuntimeError("observer startup JSON timed out") from exc
        if not line:
            self._terminate_failed_start(process)
            raise RuntimeError("observer exited before startup JSON")
        try:
            startup = json.loads(line)
        except json.JSONDecodeError as exc:
            self._terminate_failed_start(process)
            raise RuntimeError("observer emitted invalid startup JSON") from exc

        def drain_stdout() -> None:
            assert process.stdout is not None
            try:
                for _ in process.stdout:
                    pass
            finally:
                process.stdout.close()

        threading.Thread(target=drain_stdout, daemon=True).start()
        identity = f"popen:{process.pid}"
        self._processes[identity] = process
        return {"startup": startup, "ownership": {"pid": process.pid, "identity": identity}}

    @staticmethod
    def _terminate_failed_start(process: subprocess.Popen[str]) -> None:
        if process.poll() is not None:
            return
        process.terminate()
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.kill()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                # The failed-start error must survive an unkillable child.
                pass

    def stop(self, ownership: dict[str, Any], *, timeout: float) -> dict[str, Any]:
        identity = str(ownership.get("identity") or "")
        process = self._processes.pop(identity, None)
        if process is None:
            return {"exit_code": None, "identity_verified": False,
                    "warning": "observer process identity unavailable; manual cleanup required"}
        if process.poll() is None:
            if process.stdin is not None:
                process.stdin.close()  # EOF asks the Windows observer to flush and exit.
            else:
                process.terminate()
            try:
                process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                process.kill()
                try:
                    process.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    return {
                        "exit_code": None,
                        "identity_verified": True,
                        "forced": True,
                        "warning": "observer did not exit after forced termination",
                    }
        result = {"exit_code": process.returncode, "identity_verified": True}
        if os.name == "nt" and process.returncode:
            result["warning"] = "observer exited before graceful finalize"
        return result


class SubprocessObserverAdapter:
    def __init__(
        self,
        *,
        command: list[str],
        config_path: Path,
        launcher: Any | None = None,
        startup_timeout: float = 20,
        stop_timeout: float = 10,
        evidence_root: Path | None = None,
        public_gateway_url: str | None = None,
        slots: list[dict[str, Any]] | None = None,
    ):
        if not command:
            raise ValueError("observer command is required")
        self.command = list(command)
        self.config_path = Path(config_path)
        self.launcher = launcher or ProcessLauncher()
        self.startup_timeout = startup_timeout
        self.stop_timeout = stop_timeout
        self.evidence_root = Path(evidence_root) if evidence_root else None
        self.public_gateway_url = public_gateway_url
        self.slots = list(slots or [])
        self._slots_in_use: set[int] = set()
        self._slot_lock = threading.Lock()

    def health(self) -> dict[str, Any]:
        executable, detail = self.launcher.executable_ready(self.command[0])
        config_readable = self.config_path.is_file() and os.access(self.config_path, os.R_OK)
        ready = executable and config_readable
        return {
            "configured": True, "executable": executable, "config_readable": config_readable,
            "health": ready, "ready": ready,
            "detail": detail if not executable else str(self.config_path),
        }

    def start(self, request: dict[str, Any], *, sequence_token: str,
              gateway_control_token: str, auth_headers: dict[str, str] | None = None) -> dict[str, Any]:
        operator_control_token = secrets.token_urlsafe(32)
        argv = [
            *self.command,
            "--run", request["run_id"],
            "--config", str(self.config_path),
            "--upstream", request["upstream"],
        ]
        for origin in request.get("allowed_origins") or ():
            argv.extend(["--allowed-origin", str(origin)])
        if request.get("session_cookies"):
            argv.append("--session-cookies")
        if self.evidence_root is not None:
            argv.extend(["--evidence-dir", str(self.evidence_root)])
        if request.get("max_requests_per_second"):
            argv.extend(["--max-requests-per-second", str(request["max_requests_per_second"])])
        env = dict(os.environ)
        if os.name == "nt":
            env["TEMPERA_OBSERVER_STOP_ON_EOF"] = "1"
        env["TEMPERA_SEQUENCE_TOKEN"] = sequence_token
        env["TEMPERA_GATEWAY_CONTROL_TOKEN"] = gateway_control_token
        env["TEMPERA_OPERATOR_CONTROL_TOKEN"] = operator_control_token
        if auth_headers:
            env["TEMPERA_AUTH_HEADERS"] = json.dumps(auth_headers)
        slot_index = None
        if self.slots:
            with self._slot_lock:
                slot_index = next((index for index in range(len(self.slots)) if index not in self._slots_in_use), None)
                if slot_index is None:
                    raise RuntimeError("no free observer slot")
                self._slots_in_use.add(slot_index)
            slot = self.slots[slot_index]
            argv.extend(["--gateway-host", "127.0.0.1", "--gateway-port", str(slot["gateway_port"]),
                         "--sequence-port", str(slot["sequence_port"])])
        try:
            started = self.launcher.start_json_process(argv, env, self.startup_timeout)
        except BaseException:
            with self._slot_lock:
                self._slots_in_use.discard(slot_index)
            raise
        startup = started["startup"]
        return {
            "gateway_url": self.slots[slot_index]["public_gateway_url"] if slot_index is not None else self.public_gateway_url or startup["gateway"],
            "sequence_observer": {"address": str(startup["sequence_observer"]).removesuffix("/tcp")},
            "evidence": startup.get("evidence"),
            "operator_control_token": operator_control_token,
            "ownership": {**started["ownership"], **({"slot_index": slot_index} if slot_index is not None else {})},
        }

    def finalize(self, session: dict[str, Any]) -> dict[str, Any]:
        ownership = session.get("observer") or {}
        result = self.launcher.stop(ownership, timeout=self.stop_timeout)
        # An unverified process may still own its ports; keep that slot reserved.
        if result.get("identity_verified"):
            with self._slot_lock:
                self._slots_in_use.discard(ownership.get("slot_index"))
        return result

    def reconcile(self, ownership: dict[str, Any]) -> dict[str, Any]:
        if ownership.get("slot_index") is not None:
            self._slots_in_use.add(ownership["slot_index"])
        return {
            "identity_verified": False,
            "warning": "observer process identity cannot be recovered after controller restart; manual cleanup required",
        }

