from __future__ import annotations

import os
import shutil
import signal
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any


class ProcessRunner:
    def executable_ready(self, executable: str) -> tuple[bool, str]:
        resolved = shutil.which(executable) if not Path(executable).is_absolute() else executable
        ready = bool(resolved and os.access(resolved, os.X_OK))
        return ready, str(resolved or "executable not found")

    def start(self, argv: list[str]) -> dict[str, Any]:
        process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, shell=False)
        expected_executable = str(Path(argv[0]).resolve())
        deadline = time.monotonic() + 1
        identity = None
        while time.monotonic() < deadline:
            identity = self._identity(process.pid)
            if identity and identity.endswith(f":{expected_executable}"):
                break
            if process.poll() is not None:
                raise RuntimeError(f"capture process exited during startup: {process.returncode}")
            time.sleep(0.01)
        else:
            raise RuntimeError("capture process identity did not stabilize")
        return {
            "pid": process.pid,
            "identity": identity,
            "executable": expected_executable,
            "argv": argv,
        }

    def stop(self, ownership: dict[str, Any], *, timeout: float) -> dict[str, Any]:
        pid = int(ownership["pid"])
        expected = ownership.get("identity")
        current = self._identity(pid)
        if not expected or current != expected:
            return {"exit_code": None, "identity_verified": False, "warning": "stale PID not killed"}
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            return {"exit_code": 0, "identity_verified": True, "already_exited": True}
        except (PermissionError, OSError) as exc:
            return {
                "exit_code": None,
                "identity_verified": True,
                "warning": f"capture process could not be signalled: {type(exc).__name__}",
            }
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                waited, status = os.waitpid(pid, os.WNOHANG)
            except (ChildProcessError, OSError):
                return {"exit_code": 0, "identity_verified": True}
            if waited == pid:
                return {"exit_code": os.waitstatus_to_exitcode(status), "identity_verified": True}
            time.sleep(0.05)
        os.kill(pid, signal.SIGKILL)
        try:
            _, status = os.waitpid(pid, 0)
            exit_code = os.waitstatus_to_exitcode(status)
        except (ChildProcessError, OSError):
            exit_code = -signal.SIGKILL
        return {"exit_code": exit_code, "identity_verified": True, "forced": True}

    @staticmethod
    def _identity(pid: int) -> str | None:
        proc = Path(f"/proc/{pid}/stat")
        if not proc.is_file():
            return None
        fields = proc.read_text(encoding="utf-8").split()
        executable = Path(f"/proc/{pid}/exe")
        try:
            executable_identity = str(executable.resolve(strict=True))
        except OSError:
            try:
                argv0 = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0", 1)[0]
                if not argv0:
                    return None
                executable_identity = f"cmdline:{Path(os.fsdecode(argv0)).resolve()}"
            except OSError:
                return None
        return (
            f"linux-proc:{pid}:{fields[21]}:{executable_identity}"
            if len(fields) > 21 else None
        )


class WindowsDumpcapRunner(ProcessRunner):
    """Own each dumpcap child and its Wireshark shutdown pipe for one session."""

    def __init__(self):
        self._children = {}

    def start(self, argv: list[str]) -> dict[str, Any]:
        import _winapi
        import msvcrt

        identity = uuid.uuid4().hex
        pipe_name = rf"\\.\pipe\wireshark.{identity}.signal"
        handle = _winapi.CreateNamedPipe(
            pipe_name, _winapi.PIPE_ACCESS_DUPLEX | _winapi.FILE_FLAG_FIRST_PIPE_INSTANCE,
            0, 1, 4096, 4096, 0, 0,
        )
        pipe = os.fdopen(msvcrt.open_osfhandle(handle, os.O_BINARY | os.O_WRONLY), "wb", buffering=0)
        process = None
        try:
            output = Path(argv[argv.index("-w") + 1])
            if output.exists():
                raise FileExistsError(output)
            # Wireshark 4.6 uses a separate inherited handle for child status
            # and a named pipe for shutdown (including parent disconnect).
            with open(os.devnull, "wb") as status:
                status_handle = msvcrt.get_osfhandle(status.fileno())
                os.set_handle_inheritable(status_handle, True)
                startup = subprocess.STARTUPINFO(lpAttributeList={"handle_list": [status_handle]})
                process = subprocess.Popen(
                    [*argv, "--signal-pipe", identity, "-Z", str(status_handle)],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=subprocess.CREATE_NO_WINDOW, startupinfo=startup,
                )
            deadline = time.monotonic() + 10
            while process.poll() is None:
                if output.is_file() and output.stat().st_size >= 28:
                    self._children[identity] = (process, pipe)
                    return {"pid": process.pid, "identity": identity, "executable": argv[0], "argv": argv}
                if time.monotonic() >= deadline:
                    raise TimeoutError("dumpcap did not initialize its capture file")
                time.sleep(0.02)
            raise RuntimeError(f"dumpcap exited during startup: {process.returncode}")
        except BaseException:
            pipe.close()
            if process is not None:
                process.kill()
                process.wait()
            raise

    def stop(self, ownership: dict[str, Any], *, timeout: float) -> dict[str, Any]:
        identity = ownership.get("identity")
        child = self._children.get(identity)
        if child is None or child[0].pid != ownership.get("pid"):
            return {"exit_code": None, "identity_verified": False, "warning": "capture handle unavailable"}
        process, pipe = self._children.pop(identity)
        result = {"identity_verified": True}
        try:
            if process.poll() is None:
                pipe.write(b"QUIT")
            else:
                result["warning"] = "dumpcap exited before session finalize"
        except OSError:
            result["warning"] = "dumpcap control pipe closed early"
        finally:
            pipe.close()
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
            result.update(forced=True, warning="dumpcap required forced termination")
        if process.returncode:
            result.setdefault("warning", "dumpcap exited with an error")
        return {**result, "exit_code": process.returncode}


class DumpcapAdapter:
    def __init__(self, executable: str, *, runner: Any | None = None, stop_timeout: float = 10):
        self.executable = executable
        self.runner = runner or (WindowsDumpcapRunner() if os.name == "nt" else ProcessRunner())
        self.stop_timeout = stop_timeout
        self._stopped: dict[str, dict[str, Any]] = {}

    def health(self) -> dict[str, Any]:
        ready, detail = self.runner.executable_ready(self.executable)
        return {"configured": bool(self.executable), "executable": ready, "ready": ready, "detail": detail}

    def start(self, run_id: str, output_path: Path, interface: str, bpf: str) -> dict[str, Any]:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        argv = [self.executable, "-i", interface, "-f", bpf, "-w", str(output_path)]
        ownership = self.runner.start(argv)
        ownership["run_id"] = run_id
        ownership["output_path"] = str(output_path)
        return ownership

    def reconcile(self, ownership: dict[str, Any]) -> dict[str, Any]:
        return {
            "identity_verified": False,
            "warning": "dumpcap process identity cannot be safely recovered; stale PID not killed",
        }

    def stop(self, ownership: dict[str, Any], output_path: Path) -> dict[str, Any]:
        key = f"{ownership.get('pid')}:{ownership.get('identity')}"
        if key in self._stopped:
            return dict(self._stopped[key])
        stopped = self.runner.stop(ownership, timeout=self.stop_timeout)
        warning = None
        if output_path.is_file():
            try:
                # Evidence is immutable to consumers, but must be readable by the
                # Console service through the shared evidence group.
                output_path.chmod(0o640)
            except OSError as exc:
                warning = f"capture permissions could not be sealed: {exc}"
        result = {
            **stopped,
            "path": str(output_path),
            "exists": output_path.is_file(),
            "bytes": output_path.stat().st_size if output_path.is_file() else 0,
        }
        if warning:
            result["warning"] = warning
        self._stopped[key] = result
        return dict(result)


class DisabledCaptureAdapter:
    """Container-safe capture adapter when packet capture capabilities are unavailable."""

    def health(self) -> dict[str, Any]:
        return {"configured": False, "executable": False, "ready": True,
                "detail": "packet capture disabled; Gateway observer evidence remains enabled"}

    def start(self, run_id: str, output_path: Path, interface: str, bpf: str) -> dict[str, Any]:
        return {"run_id": run_id, "disabled": True, "path": str(output_path),
                "interface": interface, "bpf": bpf}

    def reconcile(self, ownership: dict[str, Any]) -> dict[str, Any]:
        return {"identity_verified": True}

    def stop(self, ownership: dict[str, Any], output_path: Path) -> dict[str, Any]:
        return {"path": str(output_path), "exists": False, "bytes": 0,
                "identity_verified": True,
                "warning": "packet capture disabled in the Docker deployment"}

