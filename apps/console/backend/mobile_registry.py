"""Console-safe view of host-local Android enrollments.

The registry file may contain ADB serials, but this module intentionally
returns only opaque device references and approved package names.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

_DEVICE_REF = re.compile(r"android-[a-f0-9]{16}$")
_PACKAGE = re.compile(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+$")


def enrolled_mobile_options() -> list[dict[str, object]]:
    configured = os.environ.get("TEMPERA_MOBILE_ENROLLMENTS_FILE")
    if not configured:
        return []
    try:
        registry = json.loads(Path(configured).read_text(encoding="utf-8"))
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
