"""Narrow ADB transport used by the mobile assessment adapter.

There is intentionally no public generic shell method.  Every ADB invocation
is an explicit, read-only query defined in this module.
"""
from __future__ import annotations

import subprocess
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path


class AdbTransportError(RuntimeError):
    """ADB could not be started or returned an unusable response."""


@dataclass(frozen=True)
class AdbDevice:
    serial: str
    state: str


class AdbTransport:
    """A constrained local ADB client; it never invokes a command shell."""

    _BASELINE_PROPERTIES = (
        "ro.product.manufacturer",
        "ro.product.model",
        "ro.build.version.release",
        "ro.build.version.sdk",
        "ro.build.version.security_patch",
        "ro.boot.verifiedbootstate",
    )

    def __init__(self, executable: str | Path = "adb", *, server_host: str | None = None, server_port: int | None = None) -> None:
        self._executable = str(executable)
        if server_host is not None and not re.fullmatch(r"[A-Za-z0-9.-]+", server_host):
            raise ValueError("ADB server host is invalid")
        if server_port is not None and not 1 <= server_port <= 65535:
            raise ValueError("ADB server port is invalid")
        self._server = (server_host, server_port) if server_host else None

    def devices(self) -> tuple[AdbDevice, ...]:
        output = self._run(("devices",))
        devices: list[AdbDevice] = []
        for line in output.splitlines()[1:]:
            parts = line.split()
            if len(parts) >= 2:
                devices.append(AdbDevice(serial=parts[0], state=parts[1]))
        return tuple(devices)

    def baseline_properties(self, serial: str) -> dict[str, str]:
        if not serial:
            raise ValueError("serial is required")
        return {
            prop: self._run(("-s", serial, "shell", "getprop", prop)).strip()
            for prop in self._BASELINE_PROPERTIES
        }

    def pull_base_apk(self, serial: str, package_name: str, destination: str | Path) -> Path:
        """Copy only one approved package's base APK to a caller-owned temp path."""
        if not serial:
            raise ValueError("serial is required")
        if not package_name:
            raise ValueError("package_name is required")
        package_paths = self._run(("-s", serial, "shell", "pm", "path", package_name))
        candidates = [
            line.removeprefix("package:").strip()
            for line in package_paths.splitlines()
            if line.startswith("package:")
        ]
        base_apks = [item for item in candidates if item.endswith("/base.apk")]
        if len(base_apks) != 1:
            raise AdbTransportError("approved package does not expose one base APK")
        destination_path = Path(destination)
        destination_path.parent.mkdir(parents=True, exist_ok=True)
        self._run(("-s", serial, "pull", base_apks[0], str(destination_path)))
        return destination_path

    def launch_approved_package(self, serial: str, package_name: str) -> bool:
        """Launch only the approved package's launcher activity.

        No extras, URI, component name, or shell text is accepted from a caller.
        The boolean says only whether Android accepted the launch request.
        """
        output = self._run(("-s", serial, "shell", "monkey", "-p", package_name,
                            "-c", "android.intent.category.LAUNCHER", "1"))
        return "Events injected: 1" in output

    def foreground_package_matches(self, serial: str, package_name: str) -> bool:
        """Check the focused Android window without returning its title or content."""
        output = self._run(("-s", serial, "shell", "dumpsys", "window", "windows"))
        return package_name in output

    def _run(self, args: Sequence[str]) -> str:
        try:
            prefix = ("-H", self._server[0], "-P", str(self._server[1] or 5037)) if self._server else ()
            completed = subprocess.run(
                [self._executable, *prefix, *args],
                check=False,
                shell=False,
                capture_output=True,
                text=True,
                timeout=15,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise AdbTransportError(f"ADB transport unavailable: {type(exc).__name__}") from exc
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout).strip()
            raise AdbTransportError(f"ADB command failed: {detail or completed.returncode}")
        return completed.stdout
