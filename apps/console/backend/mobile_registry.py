"""Console-safe view of host-local Android enrollments.

The registry file may contain ADB serials, but this module intentionally
returns only opaque device references and approved package names.
"""
from __future__ import annotations

import json
import os
import re
import hashlib
import subprocess
from pathlib import Path

_DEVICE_REF = re.compile(r"android-[a-f0-9]{16}$")
_PACKAGE = re.compile(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+$")


def _registry_path() -> Path | None:
    configured = os.environ.get("TEMPERA_MOBILE_ENROLLMENTS_FILE")
    return Path(configured) if configured else None


def _device_ref(serial: str) -> str:
    return "android-" + hashlib.sha256(serial.encode("utf-8")).hexdigest()[:16]


def _adb(*args: str) -> str:
    """Run the same host-local ADB bridge used by mobile Runs."""
    command = [os.environ.get("TEMPERA_ADB_EXECUTABLE", "adb")]
    host = os.environ.get("TEMPERA_ADB_SERVER_HOST", "host.docker.internal")
    port = os.environ.get("TEMPERA_ADB_SERVER_PORT", "5037")
    command.extend(["-H", host, "-P", port, *args])
    completed = subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=8, check=False)
    if completed.returncode:
        raise RuntimeError("ADB bridge is unavailable")
    return completed.stdout


def discover_emulator_options() -> list[dict[str, object]]:
    """Discover only running Android emulators; real phones are intentionally excluded."""
    try:
        rows = _adb("devices").splitlines()[1:]
    except (OSError, subprocess.SubprocessError, RuntimeError):
        return []
    options: list[dict[str, object]] = []
    for row in rows:
        fields = row.split()
        if len(fields) != 2 or fields[1] != "device" or not re.fullmatch(r"emulator-\d+", fields[0]):
            continue
        serial = fields[0]
        try:
            packages = sorted({line.removeprefix("package:").strip() for line in _adb("-s", serial, "shell", "pm", "list", "packages").splitlines() if _PACKAGE.fullmatch(line.removeprefix("package:").strip())})
        except (OSError, subprocess.SubprocessError, RuntimeError):
            packages = []
        options.append({"device_ref": _device_ref(serial), "packages": packages})
    return options


def enroll_emulator(device_ref: str, package_name: str) -> dict[str, object]:
    """Persist one selected emulator/package pair without exposing its ADB serial."""
    if not _DEVICE_REF.fullmatch(device_ref) or not _PACKAGE.fullmatch(package_name):
        raise ValueError("invalid mobile enrollment")
    discovered = discover_emulator_options()
    selected = next((item for item in discovered if item["device_ref"] == device_ref and package_name in item["packages"]), None)
    if not selected:
        raise ValueError("approved emulator or installed package was not found")
    serial = next(row.split()[0] for row in _adb("devices").splitlines()[1:] if row.split() and _device_ref(row.split()[0]) == device_ref)
    path = _registry_path()
    if path is None:
        raise ValueError("mobile enrollment storage is not configured")
    try:
        registry = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        registry = {"enrollments": []}
    entries = registry.setdefault("enrollments", [])
    if not isinstance(entries, list):
        raise ValueError("mobile enrollment storage is invalid")
    entry = next((item for item in entries if isinstance(item, dict) and item.get("device_ref") == device_ref), None)
    if entry is None:
        entry = {"device_ref": device_ref, "adb_serial": serial, "approved_packages": [], "allow_runtime_observation": True, "allow_emulator_capture": True, "allow_emulator_live_preview": True}
        entries.append(entry)
    packages = set(entry.get("approved_packages", []))
    packages.add(package_name)
    entry["adb_serial"] = serial
    entry["approved_packages"] = sorted(packages)
    path.parent.mkdir(parents=True, exist_ok=True)
    # The Console image has a read-only root filesystem.  The enrollment file
    # itself is an explicit writable bind mount, but its parent cannot host a
    # sibling temporary file, so update this small local registry in place.
    path.write_text(json.dumps(registry, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"device_ref": device_ref, "approved_packages": entry["approved_packages"]}


def enrolled_mobile_options() -> list[dict[str, object]]:
    path = _registry_path()
    if not path:
        return []
    try:
        registry = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return []
    entries = registry.get("enrollments") if isinstance(registry, dict) else None
    if not isinstance(entries, list):
        return []
    options: list[dict[str, object]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        device_ref = entry.get("device_ref")
        packages = entry.get("approved_packages")
        if not isinstance(device_ref, str) or not _DEVICE_REF.fullmatch(device_ref) or not isinstance(packages, list):
            continue
        approved = sorted({item for item in packages if isinstance(item, str) and _PACKAGE.fullmatch(item)})
        if approved:
            options.append({"device_ref": device_ref, "approved_packages": approved})
    return options


def is_locally_enrolled(device_ref: str, package_name: str) -> bool:
    return any(
        item["device_ref"] == device_ref and package_name in item["approved_packages"]
        for item in enrolled_mobile_options()
    )
