"""Passive Wi-Fi gateway and neighbor evidence for a local Windows seed IP.

The local route and neighbor tables identify leads. Reading them sends no
packets to the gateway or its peers, and neither table is a router inventory.
"""

from __future__ import annotations

import ipaddress
import json
import os
import subprocess

from .importers import _address

_WINDOWS_WIFI_SNAPSHOT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$items = @(
    Get-NetAdapter -ErrorAction Stop |
        Where-Object { $_.Status -eq 'Up' -and [int]$_.NdisPhysicalMedium -eq 9 } |
        ForEach-Object {
            $adapter = $_
            $ips = @(Get-NetIPAddress -InterfaceIndex $adapter.ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue |
                Where-Object { $_.AddressState -eq 'Preferred' } |
                ForEach-Object { $_.IPAddress })
            $gateways = @(Get-NetRoute -InterfaceIndex $adapter.ifIndex -AddressFamily IPv4 -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue |
                Where-Object { $_.NextHop -ne '0.0.0.0' } |
                ForEach-Object { $_.NextHop })
            $neighbors = @(Get-NetNeighbor -InterfaceIndex $adapter.ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue |
                Where-Object { $_.State -in @('Reachable', 'Stale', 'Delay', 'Probe') } |
                ForEach-Object { [pscustomobject]@{ ip = $_.IPAddress; state = [string]$_.State } })
            [pscustomobject]@{ interface = $adapter.Name; ips = $ips; gateways = $gateways; neighbors = $neighbors }
        }
)
ConvertTo-Json -InputObject $items -Depth 6 -Compress
"""


def _usable_ipv4(value: object) -> str | None:
    try:
        address = ipaddress.ip_address(_address(value))
    except (TypeError, ValueError):
        return None
    if (
        address.version != 4
        or address.is_unspecified
        or address.is_loopback
        or address.is_multicast
        or address.is_link_local
        or address == ipaddress.IPv4Address("255.255.255.255")
    ):
        return None
    return str(address)


def wifi_gateway_observations(seed_ip: str) -> list[dict]:
    """Return local Wi-Fi leads only when the seed belongs to that adapter."""
    if os.name != "nt" or _usable_ipv4(seed_ip) is None:
        return []
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _WINDOWS_WIFI_SNAPSHOT],
            capture_output=True,
            check=False,
            timeout=15,
            encoding="utf-8",
            errors="replace",
        )
        if result.returncode != 0:
            return []
        adapters = json.loads(result.stdout.lstrip("\ufeff"))
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return []
    if not isinstance(adapters, list):
        return []
    observations = []
    for adapter in adapters:
        if not isinstance(adapter, dict):
            continue
        addresses = {_usable_ipv4(value) for value in adapter.get("ips", [])}
        if seed_ip not in addresses:
            continue
        interface = str(adapter.get("interface", ""))[:128]
        if not interface:
            continue
        gateways = sorted({
            address for value in adapter.get("gateways", [])
            if (address := _usable_ipv4(value)) is not None and address != seed_ip
        })
        for gateway in gateways:
            observations.append({
                "kind": "wifi_gateway", "value": gateway,
                "details": {"interface": interface, "source": "local_default_route"},
            })
        neighbors = set()
        for row in adapter.get("neighbors", []):
            if not isinstance(row, dict):
                continue
            address = _usable_ipv4(row.get("ip"))
            if address and address != seed_ip:
                neighbors.add((address, str(row.get("state", ""))))
        for address, state in sorted(neighbors)[:256]:
            observations.append({
                "kind": "wifi_neighbor", "value": address,
                "details": {"interface": interface, "state": state,
                            "source": "local_neighbor_cache"},
            })
        observations.append({
            "kind": "wifi_gateway_coverage", "value": seed_ip,
            "details": {"interface": interface, "gateways": len(gateways),
                        "neighbors_recorded": min(len(neighbors), 256),
                        "neighbor_limit_reached": len(neighbors) > 256,
                        "router_inventory_queried": False},
        })
    return observations
