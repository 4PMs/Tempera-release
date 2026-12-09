"""Read-only APK manifest inspection for one approved Android package."""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path


class ApkInspectionError(RuntimeError):
    """The local Android build tool could not inspect the approved APK."""


@dataclass(frozen=True)
class ApkMetadata:
    """Security-relevant manifest metadata, never application data."""

    package_name: str
    version_name: str | None
    min_sdk: int | None
    target_sdk: int | None
    allow_backup: bool | None
    debuggable: bool | None
    exported_components: tuple[str, ...]
    requested_permissions: tuple[str, ...]


class ApkInspector:
    """Inspect a local APK through a fixed, non-interactive ``aapt`` API."""

    def __init__(self, executable: str | Path = "aapt") -> None:
        self._executable = str(executable)

    def inspect(self, apk_path: str | Path) -> ApkMetadata:
        path = str(apk_path)
        badging = self._run(("dump", "badging", path))
        manifest = self._run(("dump", "xmltree", path, "AndroidManifest.xml"))
        return ApkMetadata(
            package_name=_required_match(badging, r"package: name='([^']+)'"),
            version_name=_optional_match(badging, r"versionName='([^']*)'"),
            min_sdk=_optional_int(badging, r"sdkVersion:'(\d+)'"),
            target_sdk=_optional_int(badging, r"targetSdkVersion:'(\d+)'"),
            allow_backup=_manifest_boolean(manifest, "allowBackup"),
            debuggable=_manifest_boolean(manifest, "debuggable"),
            exported_components=_exported_components(manifest),
            requested_permissions=tuple(sorted(set(re.findall(r"uses-permission: name='([^']+)'", badging)))),
        )

    def _run(self, args: tuple[str, ...]) -> str:
        try:
            completed = subprocess.run(
                [self._executable, *args],
                check=False,
                shell=False,
                capture_output=True,
                text=True,
                timeout=30,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ApkInspectionError(f"APK inspector unavailable: {type(exc).__name__}") from exc
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout).strip()
            raise ApkInspectionError(f"APK inspection failed: {detail or completed.returncode}")
        return completed.stdout


def _required_match(value: str, pattern: str) -> str:
    result = re.search(pattern, value)
    if result is None:
        raise ApkInspectionError("APK package metadata is missing")
    return result.group(1)


def _optional_match(value: str, pattern: str) -> str | None:
    result = re.search(pattern, value)
    return result.group(1) if result else None


def _optional_int(value: str, pattern: str) -> int | None:
    result = _optional_match(value, pattern)
    return int(result) if result is not None else None


def _manifest_boolean(manifest: str, attribute: str) -> bool | None:
    line = next((item for item in manifest.splitlines() if f"android:{attribute}" in item), None)
    if line is None:
        return None
    lowered = line.lower()
    if "0xffffffff" in lowered or '="true"' in lowered:
        return True
    if "0x0" in lowered or '="false"' in lowered:
        return False
    return None


def _exported_components(manifest: str) -> tuple[str, ...]:
    components: list[str] = []
    current_kind: str | None = None
    current_indent = -1
    current_name: str | None = None
    explicitly_exported = False

    def finish() -> None:
        if current_kind and current_name and explicitly_exported:
            components.append(f"{current_kind}:{current_name}")

    for line in manifest.splitlines():
        indent = len(line) - len(line.lstrip())
        element = re.match(r"\s*E: (activity|activity-alias|service|receiver|provider)\b", line)
        if element:
            finish()
            current_kind = element.group(1)
            current_indent = indent
            current_name = None
            explicitly_exported = False
            continue
        if current_kind is None:
            continue
        if indent <= current_indent and line.strip().startswith("E:"):
            finish()
            current_kind = None
            current_name = None
            continue
        if indent > current_indent and "android:name" in line:
            match = re.search(r'="([^"]+)"', line)
            if match:
                current_name = match.group(1)
        if indent > current_indent and "android:exported" in line:
            explicitly_exported = "0xffffffff" in line.lower() or '="true"' in line.lower()
    finish()
    return tuple(sorted(set(components)))
