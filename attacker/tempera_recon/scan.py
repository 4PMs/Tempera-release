"""Bounded, active discovery of one explicitly supplied IP address.

Only the seed IP receives TCP/TLS/HTTP connections. Names and other addresses
learned from its responses are leads, never additional scan targets or grants.
"""

from __future__ import annotations

import http.client
import ipaddress
import re
import socket
import ssl
import tempfile
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

from .assets import persist_scan
from .importers import _address, _domain, _id
from .local_gateway import wifi_gateway_observations
from .management_inventory import discover_inventory
from .paths import local_database
from .policy import ReconPolicy


def _ports(spec: str) -> tuple[int, ...]:
    if not isinstance(spec, str) or not spec.strip():
        raise ValueError("ports must be a comma-separated list or range")
    selected: set[int] = set()
    for item in spec.split(","):
        parts = item.strip().split("-")
        if len(parts) not in (1, 2) or any(not part.isdecimal() for part in parts):
            raise ValueError("invalid TCP port selection")
        start = int(parts[0])
        end = int(parts[-1])
        if not 1 <= start <= end <= 65535:
            raise ValueError("TCP ports must be within 1-65535")
        selected.update(range(start, end + 1))
    return tuple(sorted(selected))


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.urls: set[str] = set()
        self._in_title = False
        self._title_parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self._in_title = True
        for key, value in attrs:
            if key in {"href", "src", "action"} and value:
                self.urls.add(value)

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self._title_parts.append(data)

    @property
    def title(self) -> str:
        return " ".join(" ".join(self._title_parts).split())[:200]


def _host_from_url(value: str) -> str | None:
    try:
        parsed = urlsplit(value if not value.startswith("//") else "http:" + value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            return None
        host = parsed.hostname
        try:
            return _address(host)
        except ValueError:
            return _domain(host)
    except (ValueError, UnicodeError):
        return None


def _open_port(ip: str, port: int, timeout: float) -> int | None:
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            return port
    except (OSError, TimeoutError):
        return None


def _certificate_names(ip: str, port: int, timeout: float) -> tuple[set[str], bool]:
    """Detect TLS and read SAN/CN without requiring certificate trust."""
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    try:
        with (
            socket.create_connection((ip, port), timeout=timeout) as raw,
            context.wrap_socket(raw, server_hostname=None) as tls,
        ):
            der = tls.getpeercert(binary_form=True)
    except (OSError, ValueError, ssl.SSLError):
        return set(), False
    if not der:
        return set(), True
    try:
        # CPython's decoder is available without an optional X.509 package.
        with tempfile.TemporaryDirectory() as directory:
            cert = Path(directory) / "peer.pem"
            cert.write_text(ssl.DER_cert_to_PEM_cert(der), encoding="ascii")
            decoded = ssl._ssl._test_decode_cert(str(cert))
    except (OSError, ValueError, ssl.SSLError, AttributeError):
        return set(), True
    names = {
        value for kind, value in decoded.get("subjectAltName", ()) if kind == "DNS"
    }
    for group in decoded.get("subject", ()):
        names.update(value for kind, value in group if kind == "commonName")
    result = set()
    for name in names:
        try:
            result.add(_domain(name))
        except ValueError:
            pass
    return result, True


def _http_hosts(
    ip: str, port: int, timeout: float, tls: bool
) -> tuple[int | None, dict[str, set[str]], str | None, str | None]:
    connection = (
        http.client.HTTPSConnection(
            ip, port, timeout=timeout, context=ssl._create_unverified_context()
        )
        if tls
        else http.client.HTTPConnection(ip, port, timeout=timeout)
    )
    try:
        connection.request(
            "GET",
            "/",
            headers={
                "Host": f"[{ip}]" if ":" in ip else ip,
                "User-Agent": "TemperaRecon/1",
            },
        )
        response = connection.getresponse()
        raw_body = response.read(65536)
        charset = response.headers.get_content_charset() or "utf-8"
        try:
            body = raw_body.decode(charset, errors="replace")
        except LookupError:
            body = raw_body.decode("utf-8", errors="replace")
        urls = {("Location", response.getheader("Location") or "")}
        links = _Links()
        links.feed(body)
        urls.update(("HTML", value) for value in links.urls)
        urls.update(
            ("body-url", value) for value in re.findall(r"https?://[^\s\"'<>]+", body)
        )
        urls.update(
            ("Link", value)
            for value in re.findall(r"<([^>]+)>", response.getheader("Link") or "")
        )
        hosts: dict[str, set[str]] = {}
        for origin, url in urls:
            if host := _host_from_url(url):
                hosts.setdefault(host, set()).add(origin)
        return response.status, hosts, response.getheader("Server"), links.title
    except (
        OSError,
        TimeoutError,
        http.client.HTTPException,
        ssl.SSLError,
        UnicodeError,
    ):
        return None, {}, None, None
    finally:
        connection.close()


def _resolve(name: str) -> set[str]:
    try:
        return {
            str(ipaddress.ip_address(row[4][0]))
            for row in socket.getaddrinfo(name, None, type=socket.SOCK_STREAM)
        }
    except (OSError, ValueError):
        return set()


def _target_ip(value: str, policy: ReconPolicy) -> tuple[str, str | None]:
    """Return one canonical IP and, for a DNS URL, its hostname."""
    try:
        return _address(value), None
    except ValueError:
        pass
    if (
        not isinstance(value, str)
        or not value
        or value != value.strip()
        or not value.isprintable()
        or any(character.isspace() for character in value)
        or "\\" in value
    ):
        raise ValueError("expected an IP literal or HTTP(S) URL")
    try:
        target = urlsplit(value)
        if (
            target.scheme.lower() not in {"http", "https"}
            or not target.hostname
            or target.username is not None
            or target.password is not None
            or target.port == 0
        ):
            raise ValueError
        host = target.hostname.encode("idna").decode("ascii")
    except (UnicodeError, ValueError):
        raise ValueError("expected an IP literal or HTTP(S) URL") from None
    try:
        return _address(host), None
    except ValueError:
        host = _domain(host)
    if not policy.allows("forward_dns", "dns", "active_network"):
        raise ValueError("URL hostname resolution is denied by Recon policy")
    try:
        resolved = {
            _address(row[4][0])
            for row in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
        }
    except (OSError, ValueError):
        resolved = set()
    if not resolved:
        raise ValueError("URL hostname did not resolve to an IP address")
    selected = min(
        resolved,
        key=lambda address: (
            ipaddress.ip_address(address).version != 4,
            int(ipaddress.ip_address(address)),
        ),
    )
    return selected, host


def collect(
    ip: str,
    ports: tuple[int, ...],
    *,
    timeout: float,
    workers: int,
    max_names: int = 256,
    management_access: str = "none",
    policy: ReconPolicy | None = None,
) -> list[dict]:
    """Collect bounded observations; never connect to a discovered address."""
    when = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    rows: list[dict] = []
    policy = policy or ReconPolicy()

    def add(kind: str, value: str, details: dict | None = None) -> None:
        rows.append(
            {
                "record_id": f"obs-{len(rows) + 1:06d}",
                "kind": kind,
                "value": value,
                "details": details or {},
                "observed_at": when,
            }
        )

    def allowed(tool: str, *capabilities: str) -> bool:
        if policy.allows(tool, *capabilities):
            return True
        add("source_coverage", tool, {"status": "skipped_policy",
                                      "capabilities": list(capabilities), "complete": False})
        return False

    tcp_allowed = allowed("tcp_connect", "network_scan", "active_network")
    tls_allowed = allowed("tls_probe", "network_scan", "active_network")
    http_allowed = allowed("http_probe", "network_scan", "active_network")
    reverse_dns_allowed = allowed("reverse_dns", "dns", "active_network")
    forward_dns_allowed = allowed("forward_dns", "dns", "active_network")
    gateway_allowed = allowed("wifi_route_cache", "local_host")
    management_tools = frozenset(
        tool for tool in ("ssh_inventory", "management_api")
        if management_access == "configured" and
        allowed(tool, "management", "active_network")
    )

    add(
        "coverage",
        ip,
        {"tcp_ports_attempted": len(ports) if tcp_allowed else 0,
         "port_selection": _port_summary(ports),
         "tcp_status": "attempted" if tcp_allowed else "skipped_policy"},
    )
    if gateway_allowed:
        for observation in wifi_gateway_observations(ip):
            add(observation["kind"], observation["value"], observation["details"])
    discovered: dict[str, set[str]] = {}
    if reverse_dns_allowed:
        try:
            primary, aliases, _ = socket.gethostbyaddr(ip)
            for name in (primary, *aliases):
                try:
                    discovered.setdefault(_domain(name), set()).add("ptr")
                except ValueError:
                    pass
        except OSError:
            pass

    opened = []
    if tcp_allowed:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            # Keep only a few batches of futures alive during a full 65,535-port scan.
            batch_size = workers * 4
            for start in range(0, len(ports), batch_size):
                opened.extend(
                    result
                    for result in pool.map(
                        lambda port: _open_port(ip, port, timeout),
                        ports[start : start + batch_size],
                    )
                    if result is not None
                )
    opened.sort()
    for port in opened:
        add("tcp_open", str(port), {"protocol": "tcp"})
        # Service responses can be slower than a TCP connect, especially on
        # the first request after a VM boots.
        service_timeout = max(timeout, 2.0)
        cert_names, tls = (_certificate_names(ip, port, service_timeout)
                           if tls_allowed else (set(), False))
        for name in cert_names:
            discovered.setdefault(name, set()).add(f"tls:{port}")
        # Probe every open service, including web apps on nonstandard ports.
        # A failed HTTP parse is only an unknown protocol, not a scan failure.
        status, hosts, server, title = (_http_hosts(ip, port, service_timeout, tls)
                                       if http_allowed else (None, {}, None, None))
        if status is not None:
            add(
                "http_response",
                str(port),
                {"status": status, "server": server or "", "tls": tls,
                 "title": title or ""},
            )
        for host, origins in hosts.items():
            if host != ip:
                discovered.setdefault(host, set()).add(f"http:{port}")
                add(
                    "http_reference",
                    host,
                    {"port": port, "origin": sorted(origins)},
                )

    # Management credentials are used only when the caller explicitly opts in.
    # Returned assets are registered but never probed by this scan.
    if management_access == "configured":
        if management_tools:
            for observation in discover_inventory(
                ip, set(opened) if tcp_allowed else None, timeout=max(timeout, 10),
                allowed_tools=management_tools,
            ):
                add(observation["kind"], observation["value"], observation["details"])
        else:
            add("management_inventory", ip, {"source": "operator_policy",
                                              "status": "skipped_policy", "complete": False,
                                              "asset_count": None})
    else:
        add("management_inventory", ip, {"source": "operator_choice",
                                          "status": "not_requested", "complete": False,
                                          "asset_count": None})

    names_resolved = 0
    names_seen = 0
    for name in sorted(discovered):
        sources = sorted(discovered[name])
        try:
            address = _address(name)
        except ValueError:
            address = None
        if address is not None:
            add("linked_ip", address, {"via": sources})
            continue
        names_seen += 1
        lookup_attempted = forward_dns_allowed and names_resolved < max_names
        resolved = sorted(_resolve(name)) if lookup_attempted else []
        if lookup_attempted:
            names_resolved += 1
        add("discovered_name", name, {
            "via": sources, "resolved_ips": resolved,
            "resolution_attempted": lookup_attempted,
        })
        if ip in resolved:
            add("dns_address", name, {"via": sources})
        for other in resolved:
            if other != ip:
                add("linked_ip", other, {"via": [f"dns:{name}"]})
    if forward_dns_allowed and names_seen > max_names:
        add(
            "coverage_limit",
            ip,
            {"names_discovered": names_seen, "names_resolved": names_resolved},
        )
    return rows


def _port_summary(ports: tuple[int, ...]) -> str:
    return (
        "1-65535"
        if len(ports) == 65535
        else ",".join(map(str, ports[:64])) + ("..." if len(ports) > 64 else "")
    )


def scan_ip(
    seed_ip: str,
    *,
    database: str | Path = "recon.sqlite",
    task_id: str | None = None,
    ports: str = "1-65535",
    timeout: float = 0.4,
    workers: int = 256,
    max_names: int = 256,
    management_access: str = "none",
    denied_tools: tuple[str, ...] = (),
    denied_capabilities: tuple[str, ...] = (),
) -> dict:
    """Resolve an IP or HTTP(S) URL, then scan one IP and persist its report."""
    policy = ReconPolicy(frozenset(denied_tools), frozenset(denied_capabilities))
    selected = _ports(ports)
    if management_access not in {"none", "configured"}:
        raise ValueError("management_access must be 'none' or 'configured'")
    if (
        not 0.05 <= timeout <= 10
        or not 1 <= workers <= 512
        or not 1 <= max_names <= 4096
    ):
        raise ValueError("timeout must be 0.05-10 seconds, workers 1-512, names 1-4096")
    database = local_database(database)
    ip, hostname = _target_ip(seed_ip, policy)
    task_id = _id(f"ip:{ip}" if task_id is None else task_id, "task_id")
    observations = collect(
        ip, selected, timeout=timeout, workers=workers, max_names=max_names,
        management_access=management_access, policy=policy
    )
    if hostname is not None:
        observations.append({
            "record_id": f"obs-{len(observations) + 1:06d}",
            "kind": "dns_address", "value": hostname,
            "details": {"via": ["url_seed"]},
            "observed_at": observations[0]["observed_at"],
        })
    return persist_scan(
        database, task_id, ip, seed_ip, "scan-" + uuid.uuid4().hex, observations
    )
