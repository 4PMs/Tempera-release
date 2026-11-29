"""Per-run tool and capability denial for Recon collection."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_NAME = re.compile(r"[a-z][a-z0-9_]{0,63}")
CAPABILITIES = frozenset({"active_network", "network_scan", "dns", "management", "local_host"})
TOOLS = frozenset({"tcp_connect", "tls_probe", "http_probe", "reverse_dns",
                   "forward_dns", "wifi_route_cache", "ssh_inventory",
                   "management_api", "nmap"})


@dataclass(frozen=True)
class ReconPolicy:
    denied_tools: frozenset[str] = field(default_factory=frozenset)
    denied_capabilities: frozenset[str] = field(default_factory=frozenset)

    def __post_init__(self) -> None:
        tools = frozenset(self.denied_tools)
        capabilities = frozenset(self.denied_capabilities)
        if any(not isinstance(name, str) or not _NAME.fullmatch(name) for name in tools):
            raise ValueError("denied_tools must contain tool identifiers")
        if not tools <= TOOLS:
            raise ValueError("unknown denied tool")
        if not capabilities <= CAPABILITIES:
            raise ValueError("unknown denied capability")
        object.__setattr__(self, "denied_tools", tools)
        object.__setattr__(self, "denied_capabilities", capabilities)

    def allows(self, tool: str, *capabilities: str) -> bool:
        return tool not in self.denied_tools and not (self.denied_capabilities & set(capabilities))
