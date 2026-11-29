"""Optional, profile-driven inventory over a trusted SSH management endpoint.

The core knows no hypervisor product, remote command, or vendor response shape.
An operator-owned profile binds an exact seed IP to a read-only inventory command
and declares how JSON rows become typed assets. Discovered assets are not probed.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

_USER = re.compile(r"[A-Za-z_][A-Za-z0-9_-]{0,31}")
_SEGMENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
_KIND = re.compile(r"[a-z][a-z0-9_]{0,31}")
_MAX_BYTES = 4 * 1024 * 1024
_MAX_ASSETS = 10_000


class _InventoryError(Exception):
    def __init__(self, status: str):
        self.status = status
        super().__init__(status)


def _profile(ip: str) -> dict | None:
    path = os.environ.get("TEMPERA_RECON_INVENTORY_PROFILE")
    if not path:
        return None
    try:
        profile = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(profile, dict) or profile.get("version") != 1:
            raise ValueError("profile version")
        hosts = profile["hosts"]
        if not isinstance(hosts, list) or not hosts or any(
            not isinstance(host, str) for host in hosts
        ):
            raise ValueError("hosts")
        hosts = {str(ipaddress.ip_address(host)) for host in hosts}
        if ip not in hosts:
            return None
        if profile.get("transport") != "ssh":
            raise ValueError("transport")
        port = profile.get("port", 22)
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("port")
        user = profile["ssh_user"]
        if not isinstance(user, str) or not _USER.fullmatch(user):
            raise ValueError("ssh_user")
        command = profile["command"]
        if (not isinstance(command, str) or not 1 <= len(command) <= 1024 or
                any(not character.isprintable() for character in command)):
            raise ValueError("command")
        fields = profile["fields"]
        if not isinstance(fields, dict) or not all(
            isinstance(fields.get(key), str) and _SEGMENT.fullmatch(fields[key])
            for key in ("id", "kind", "name", "status")
        ):
            raise ValueError("fields")
        if "node" in fields and (
            not isinstance(fields["node"], str) or not _SEGMENT.fullmatch(fields["node"])
        ):
            raise ValueError("node field")
        kind_map = profile["kind_map"]
        if (not isinstance(kind_map, dict) or not kind_map or
                any(not isinstance(key, str) or not _SEGMENT.fullmatch(key) or
                    not isinstance(value, str) or not _KIND.fullmatch(value)
                    for key, value in kind_map.items())):
            raise ValueError("kind_map")
        items_path = profile.get("items_path", "")
        if not isinstance(items_path, str) or (
            items_path and any(not _SEGMENT.fullmatch(part) for part in items_path.split("."))
        ):
            raise ValueError("items_path")
        identity = profile.get("ssh_identity", "")
        if not isinstance(identity, str) or (identity and not Path(identity).is_file()):
            raise _InventoryError("ssh_identity_missing")
        scope = profile.get("scope", "host")
        if not isinstance(scope, str) or not _KIND.fullmatch(scope):
            raise ValueError("scope")
        return {**profile, "port": port, "scope": scope,
                "items_path": items_path, "ssh_identity": identity}
    except (OSError, UnicodeError, KeyError, ValueError, TypeError) as exc:
        raise _InventoryError("inventory_profile_invalid") from exc


def _ssh_json(ip: str, profile: dict, timeout: float) -> object:
    ssh = shutil.which("ssh")
    if ssh is None:
        raise _InventoryError("ssh_unavailable")
    argv = [ssh, "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
            "-o", "ConnectTimeout=5", "-o", "NumberOfPasswordPrompts=0",
            "-p", str(profile["port"])]
    if profile["ssh_identity"]:
        argv.extend(["-o", "IdentitiesOnly=yes", "-i", profile["ssh_identity"]])
    argv.extend([f"{profile['ssh_user']}@{ip}", profile["command"]])
    try:
        result = subprocess.run(argv, capture_output=True, check=False,
                                timeout=max(timeout, 20), encoding="utf-8",
                                errors="replace")
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise _InventoryError("ssh_connection_failed") from exc
    if result.returncode:
        reason = result.stderr.lower()
        if "host identification has changed" in reason or "host key verification failed" in reason:
            raise _InventoryError("ssh_host_key_untrusted")
        if "permission denied" in reason or "publickey" in reason:
            raise _InventoryError("ssh_authentication_failed")
        raise _InventoryError("inventory_command_failed")
    if len(result.stdout.encode("utf-8")) > _MAX_BYTES:
        raise _InventoryError("inventory_response_too_large")
    try:
        return json.loads(result.stdout)
    except ValueError as exc:
        raise _InventoryError("inventory_response_invalid") from exc


def _rows(payload: object, profile: dict, ip: str) -> tuple[list[dict], str]:
    for part in profile["items_path"].split(".") if profile["items_path"] else ():
        if not isinstance(payload, dict) or part not in payload:
            raise _InventoryError("inventory_response_invalid")
        payload = payload[part]
    if not isinstance(payload, list):
        raise _InventoryError("inventory_response_invalid")
    fields, mapping = profile["fields"], profile["kind_map"]
    assets: dict[tuple[str, str], dict] = {}
    invalid = False
    for item in payload:
        if not isinstance(item, dict):
            invalid = True
            continue
        raw_kind = item.get(fields["kind"])
        if not isinstance(raw_kind, str) or raw_kind not in mapping:
            continue
        raw_id = item.get(fields["id"])
        if type(raw_id) not in (int, str) or not _SEGMENT.fullmatch(str(raw_id)):
            invalid = True
            continue
        node = item.get(fields["node"]) if "node" in fields else None
        if "node" in fields and (
            not isinstance(node, str) or not _SEGMENT.fullmatch(node)
        ):
            invalid = True
            continue
        name = item.get(fields["name"])
        status = item.get(fields["status"])
        name = name[:128] if isinstance(name, str) and name.isprintable() else ""
        status = status[:32] if isinstance(status, str) and status.isprintable() else "unknown"
        identifier = "/".join(part for part in (ip, node, str(raw_id)) if part)
        kind = mapping[raw_kind]
        assets[(kind, identifier)] = {"kind": kind, "identifier": identifier,
                                      "node": node, "name": name, "status": status}
    ordered = [assets[key] for key in sorted(assets)]
    if len(ordered) > _MAX_ASSETS:
        return ordered[:_MAX_ASSETS], "limit_reached"
    return ordered, "invalid_rows" if invalid else "complete"


def discover_inventory(
    ip: str, open_ports: set[int] | None, *, timeout: float = 10,
    allowed_tools: frozenset[str] = frozenset({"ssh_inventory", "management_api"}),
) -> list[dict]:
    """Collect management assets only for a seed bound by an operator profile."""
    if os.environ.get("TEMPERA_RECON_MANAGEMENT_SOURCES"):
        from .management_adapters import collect_sources

        return collect_sources(ip, timeout=timeout, allowed_tools=allowed_tools)
    if "ssh_inventory" not in allowed_tools:
        return [{"kind": "management_inventory", "value": ip,
                 "details": {"source": "ssh_inventory", "status": "skipped_policy",
                             "complete": False, "asset_count": None}}]
    try:
        if not os.environ.get("TEMPERA_RECON_INVENTORY_PROFILE"):
            raise _InventoryError("inventory_profile_missing")
        profile = _profile(ip)
        if profile is None:
            raise _InventoryError("seed_not_bound")
        if open_ports is not None and profile["port"] not in open_ports:
            raise _InventoryError("management_port_not_open")
        payload = _ssh_json(ip, profile, timeout)
        assets, status = _rows(payload, profile, ip)
    except _InventoryError as exc:
        return [{"kind": "management_inventory", "value": ip,
                 "details": {"source": "ssh_inventory", "status": exc.status,
                             "complete": False, "asset_count": None}}]
    result = [{"kind": "management_inventory", "value": ip,
               "details": {"source": "ssh_inventory", "status": status,
                           "scope": profile["scope"], "complete": status == "complete",
                           "asset_count": len(assets)}}]
    result.extend({"kind": "managed_asset", "value": asset["identifier"],
                   "details": {**asset, "source": "ssh_inventory"}} for asset in assets)
    return result
