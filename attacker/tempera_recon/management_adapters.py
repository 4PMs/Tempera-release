"""Management inventory adapters inside Recon, separate from its generic core.

One endpoint may expose several management systems. Each source is bound to an
exact IP in an operator-owned manifest; no discovered IP receives credentials.
"""

from __future__ import annotations

import base64
import hashlib
import http.client
import ipaddress
import json
import os
import re
import shutil
import ssl
import subprocess
import uuid
from importlib.metadata import entry_points
from pathlib import Path

_NAME = re.compile(r"[a-z][a-z0-9_]{0,63}")
_FIELD = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")
_TLS_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}")
_ENV = re.compile(r"[A-Z_][A-Z0-9_]*")
_MAX_BYTES = 4 * 1024 * 1024
_MAX_ASSETS = 10_000


class InventoryFailure(Exception):
    def __init__(self, status: str):
        self.status = status
        super().__init__(status)


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, ip: str, port: int, *, context: ssl.SSLContext,
                 timeout: float, tls_name: str | None):
        super().__init__(ip, port, context=context, timeout=timeout)
        self._tls_name = tls_name

    def connect(self) -> None:
        if self._tls_name is None:
            super().connect()
            return
        # TCP always connects to the authorized IP; only SNI/certificate name
        # uses the configured DNS name. HTTP redirects are never followed.
        http.client.HTTPConnection.connect(self)
        self.sock = self._context.wrap_socket(self.sock, server_hostname=self._tls_name)


def _env(config: dict, key: str) -> str:
    name = config.get(key)
    if not isinstance(name, str) or not _ENV.fullmatch(name):
        raise InventoryFailure("credentials_not_configured")
    value = os.environ.get(name, "")
    if not value:
        raise InventoryFailure("credentials_unavailable")
    return value


def _ssh(ip: str, config: dict, command: str, timeout: float) -> str:
    user = config.get("ssh_user")
    identity = config.get("ssh_identity")
    if not isinstance(user, str) or not _FIELD.fullmatch(user):
        raise InventoryFailure("credentials_not_configured")
    if not isinstance(identity, str) or not Path(identity).is_file():
        raise InventoryFailure("ssh_identity_missing")
    ssh = shutil.which("ssh")
    if not ssh:
        raise InventoryFailure("ssh_unavailable")
    port = config.get("port", 22)
    argv = [ssh, "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
            "-o", "IdentitiesOnly=yes", "-o", "NumberOfPasswordPrompts=0",
            "-o", "ConnectTimeout=5", "-i", identity, "-p", str(port),
            f"{user}@{ip}", command]
    try:
        result = subprocess.run(argv, capture_output=True, check=False,
                                timeout=max(timeout, 10), encoding="utf-8",
                                errors="replace")
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise InventoryFailure("connection_failed") from exc
    if result.returncode:
        reason = result.stderr.lower()
        if "host key verification failed" in reason or "host identification has changed" in reason:
            raise InventoryFailure("host_key_untrusted")
        if "permission denied" in reason or "publickey" in reason:
            raise InventoryFailure("authentication_failed")
        raise InventoryFailure("query_failed")
    if len(result.stdout.encode("utf-8")) > _MAX_BYTES:
        raise InventoryFailure("response_too_large")
    return result.stdout


def _api(ip: str, config: dict, path: str, headers: dict, timeout: float,
         method: str = "GET") -> object:
    port = config.get("port", 443)
    context = ssl.create_default_context(cafile=config.get("ca_file"))
    tls_name = config.get("tls_name")
    if tls_name is not None and (
        not isinstance(tls_name, str) or not _TLS_NAME.fullmatch(tls_name)
    ):
        raise InventoryFailure("tls_name_invalid")
    connection = _PinnedHTTPSConnection(ip, port, timeout=timeout, context=context,
                                        tls_name=tls_name)
    if tls_name:
        headers = {**headers, "Host": tls_name}
    try:
        connection.request(method, path, headers=headers)
        response = connection.getresponse()
        if response.status != (201 if method == "POST" else 200 if method == "GET" else 204):
            if response.status == 401:
                raise InventoryFailure("authentication_failed")
            if response.status == 403:
                raise InventoryFailure("permission_denied")
            if response.status == 500:
                raise InventoryFailure("query_or_result_limit_failed")
            raise InventoryFailure("query_failed")
        raw = response.read(_MAX_BYTES + 1)
    except (OSError, ValueError, http.client.HTTPException) as exc:
        raise InventoryFailure("connection_failed") from exc
    finally:
        connection.close()
    if len(raw) > _MAX_BYTES:
        raise InventoryFailure("response_too_large")
    if method == "DELETE":
        return None
    try:
        return json.loads(raw)
    except ValueError as exc:
        raise InventoryFailure("response_invalid") from exc


def _proxmox(ip: str, config: dict, timeout: float) -> list[dict]:
    token_id = _env(config, "token_id_env")
    secret = _env(config, "token_secret_env")
    payload = _api(ip, {**config, "port": config.get("port", 8006)},
                   "/api2/json/cluster/resources?type=vm",
                   {"Authorization": f"PVEAPIToken={token_id}={secret}"}, timeout)
    if not isinstance(payload, dict):
        raise InventoryFailure("response_invalid")
    return _proxmox_rows(payload.get("data"))


def _proxmox_ssh(ip: str, config: dict, timeout: float) -> list[dict]:
    raw = _ssh(ip, config,
               "pvesh get /cluster/resources --type vm --output-format json", timeout)
    try:
        payload = json.loads(raw)
    except ValueError as exc:
        raise InventoryFailure("response_invalid") from exc
    return _proxmox_rows(payload)


def _proxmox_rows(payload: object) -> list[dict]:
    if not isinstance(payload, list):
        raise InventoryFailure("response_invalid")
    result = []
    for item in payload:
        if not isinstance(item, dict) or item.get("type") not in ("qemu", "lxc"):
            result.append({})
            continue
        result.append({"kind": "vm" if item["type"] == "qemu" else "container",
                       "id": item.get("vmid"), "name": item.get("name", ""),
                       "status": item.get("status", "unknown"),
                       "node": item.get("node")})
    return result


def _vsphere(ip: str, config: dict, timeout: float) -> list[dict]:
    user = _env(config, "username_env")
    password = _env(config, "password_env")
    basic = base64.b64encode(f"{user}:{password}".encode()).decode("ascii")
    token = _api(ip, config, "/api/session", {"Authorization": f"Basic {basic}"},
                 timeout, method="POST")
    if not isinstance(token, str) or not token:
        raise InventoryFailure("response_invalid")
    headers = {"vmware-api-session-id": token}
    try:
        payload = _api(ip, config, "/api/vcenter/vm", headers, timeout)
    finally:
        try:
            _api(ip, config, "/api/session", headers, timeout, method="DELETE")
        except InventoryFailure:
            pass
    if not isinstance(payload, list):
        raise InventoryFailure("response_invalid")
    return [{"kind": "vm", "id": item.get("vm"), "name": item.get("name", ""),
             "status": item.get("power_state", "unknown")}
            if isinstance(item, dict) else {} for item in payload]


def _hyperv(ip: str, config: dict, timeout: float) -> list[dict]:
    command = (
        'powershell.exe -NoProfile -NonInteractive -Command '
        '"$ErrorActionPreference=\'Stop\'; ConvertTo-Json -InputObject '
        '@(Get-VM | ForEach-Object { [pscustomobject]@{ '
        'Id=$_.Id.ToString(); Name=$_.Name; State=$_.State.ToString() } }) '
        '-Compress"'
    )
    raw = _ssh(ip, config, command, timeout)
    try:
        payload = json.loads(raw)
    except ValueError as exc:
        raise InventoryFailure("response_invalid") from exc
    if not isinstance(payload, list):
        raise InventoryFailure("response_invalid")
    return [{"kind": "vm", "id": item.get("Id"), "name": item.get("Name", ""),
             "status": item.get("State", "unknown")}
            if isinstance(item, dict) else {} for item in payload]


def _libvirt(ip: str, config: dict, timeout: float) -> list[dict]:
    raw = _ssh(ip, config, "virsh list --all --uuid", timeout)
    rows = []
    for line in raw.splitlines():
        if not line.strip():
            continue
        try:
            identifier = str(uuid.UUID(line.strip()))
        except ValueError:
            rows.append({})
            continue
        rows.append({"kind": "vm", "id": identifier,
                     "name": "", "status": "unknown"})
    return rows


_BUILTINS = {"proxmox": ("management_api", _proxmox),
             "proxmox_ssh": ("ssh_inventory", _proxmox_ssh),
             "vsphere": ("management_api", _vsphere),
             "hyperv": ("ssh_inventory", _hyperv),
             "libvirt": ("ssh_inventory", _libvirt)}


def _auto_names(source: dict) -> tuple[str, ...]:
    names = []
    if "token_id_env" in source and "token_secret_env" in source:
        names.append("proxmox")
    if "username_env" in source and "password_env" in source:
        names.append("vsphere")
    if "ssh_user" in source and "ssh_identity" in source:
        names.extend(("proxmox_ssh", "hyperv", "libvirt"))
    return tuple(names)


def _plugin(name: str):
    for entry in entry_points(group="tempera.recon.management"):
        if entry.name == name:
            return entry.load()
    raise InventoryFailure("adapter_unavailable")


def _manifest() -> list[dict]:
    path = Path(os.environ["TEMPERA_RECON_MANAGEMENT_SOURCES"])
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or payload.get("version") != 1:
            raise ValueError("version")
        sources = payload.get("sources")
        if not isinstance(sources, list) or len(sources) > 128:
            raise ValueError("sources")
        seen = set()
        for source in sources:
            if not isinstance(source, dict):
                raise TypeError("source")
            name = source.get("id")
            if not isinstance(name, str) or not _NAME.fullmatch(name) or name in seen:
                raise ValueError("id")
            seen.add(name)
            adapter = source.get("adapter")
            if not isinstance(adapter, str) or not _NAME.fullmatch(adapter):
                raise ValueError("adapter")
            hosts = source.get("hosts")
            if (not isinstance(hosts, list) or not hosts or
                    any(not isinstance(host, str) for host in hosts)):
                raise ValueError("hosts")
            source["hosts"] = [str(ipaddress.ip_address(host)) for host in hosts]
            port = source.get("port")
            if port is not None and (type(port) is not int or not 1 <= port <= 65535):
                raise ValueError("port")
        return sources
    except (OSError, UnicodeError, ValueError, TypeError) as exc:
        raise InventoryFailure("management_sources_invalid") from exc


def _normalize(ip: str, source: dict, adapter: str, assets: object) -> tuple[list[dict], str]:
    if not isinstance(assets, list):
        raise InventoryFailure("response_invalid")
    result = {}
    invalid = False
    for item in assets:
        if not isinstance(item, dict):
            invalid = True
            continue
        kind, ident = item.get("kind"), item.get("id")
        if kind not in ("vm", "container") or type(ident) not in (str, int):
            invalid = True
            continue
        ident = str(ident)
        node = item.get("node")
        if not _FIELD.fullmatch(ident) or (node is not None and
                                          (not isinstance(node, str) or not _FIELD.fullmatch(node))):
            invalid = True
            continue
        name = item.get("name", "")
        status = item.get("status", "unknown")
        if not isinstance(name, str) or not name.isprintable():
            name = ""
            invalid = True
        if not isinstance(status, str) or not status.isprintable():
            status = "unknown"
            invalid = True
        identifier = "/".join(part for part in (ip, source["id"], adapter,
                                                 node, ident) if part)
        result[(kind, identifier)] = {"kind": kind, "identifier": identifier,
                                      "node": node, "name": name[:128],
                                      "status": status[:32], "source": source["id"],
                                      "adapter": adapter}
    ordered = [result[key] for key in sorted(result)]
    if len(ordered) > _MAX_ASSETS:
        return ordered[:_MAX_ASSETS], "limit_reached"
    return ordered, "invalid_rows" if invalid else "complete"


def collect_sources(ip: str, *, timeout: float,
                    allowed_tools: frozenset[str]) -> list[dict]:
    """Collect every configured source for this IP with isolated failures."""
    try:
        sources = _manifest()
    except InventoryFailure as exc:
        return [{"kind": "management_inventory", "value": ip,
                 "details": {"source": "management_sources", "status": exc.status,
                             "complete": False, "asset_count": None}}]
    matching = [source for source in sources if ip in source["hosts"]]
    if not matching:
        return [{"kind": "management_inventory", "value": ip,
                 "details": {"source": "management_sources", "status": "seed_not_bound",
                             "complete": False, "asset_count": None}}]
    observations = []
    for source in matching:
        names = (_auto_names(source) if source["adapter"] == "auto"
                 else (source["adapter"],))
        if not names:
            observations.append({"kind": "management_inventory", "value": ip,
                                 "details": {"source": source["id"],
                                             "status": "credentials_not_configured",
                                             "complete": False, "asset_count": None}})
            continue
        for name in names:
            builtin = _BUILTINS.get(name)
            tool = builtin[0] if builtin else source.get("tool")
            status = "adapter_unavailable"
            assets = []
            if tool not in {"ssh_inventory", "management_api"}:
                status = "adapter_unavailable"
            elif tool not in allowed_tools:
                status = "skipped_policy"
            else:
                try:
                    collector = builtin[1] if builtin else _plugin(name)
                    assets, status = _normalize(ip, source, name,
                                                collector(ip, source, timeout))
                    if name == "vsphere" and len(assets) >= 4000:
                        status = "result_limit_possible"
                except InventoryFailure as exc:
                    status = exc.status
                except Exception:  # noqa: BLE001 - isolate installed adapter failures
                    status = "adapter_failed"
            digest = hashlib.sha256(f"{source['id']}:{name}".encode()).hexdigest()[:8]
            source_id = f"{source['id'][:24]}_{name[:24]}_{digest}"
            scope = f"account_visible:{ip}:{source['id']}"
            observations.append({"kind": "management_inventory", "value": ip,
                                 "details": {"source": source_id,
                                             "adapter": name, "tool": tool,
                                             "status": status,
                                             "scope": scope,
                                             "complete": status == "complete",
                                             "asset_count": len(assets) if status in
                                             {"complete", "invalid_rows", "limit_reached",
                                              "result_limit_possible"}
                                             else None}})
            for kind in (("vm", "container") if name in {"proxmox", "proxmox_ssh"}
                         else ("vm",)):
                observations.append({"kind": "inventory_coverage", "value": kind,
                                     "details": {"source": source_id, "scope": scope,
                                                 "status": status,
                                                 "complete": status == "complete",
                                                 "observed_count": sum(
                                                     asset["kind"] == kind for asset in assets)}})
            observations.extend({"kind": "managed_asset", "value": asset["identifier"],
                                 "details": {**asset, "source": source_id}}
                                for asset in assets)
    return observations
