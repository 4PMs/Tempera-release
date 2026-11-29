"""What an environment's agreed scope says, as rules a program can check: which hosts and ports may be tested and when.

Entries are written the way Greenbone's targets take them (an address, a CIDR, an address range, a host name) plus a wildcard host (`*.example.com`).
Nothing here touches the network. A host name cannot be matched against an address or a CIDR without resolving it, so that comparison answers
None ("cannot tell") instead of guessing: the caller shows it as something to confirm, never as a pass.
"""
from __future__ import annotations

import ipaddress
import re
from datetime import datetime, time, timedelta, timezone
from typing import Any
from urllib.parse import urlsplit

try:  # a time zone database is not on every system
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
except ImportError:  # pragma: no cover
    ZoneInfo = None  # type: ignore[assignment,misc]
    ZoneInfoNotFoundError = KeyError  # type: ignore[assignment,misc]

MAX_HOSTS = 2**24
_HOSTNAME = re.compile(r"^(?=.{1,253}$)([a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9_])?)(\.[a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9_])?)*$")
_RANGE_SHORT = re.compile(r"^(\d{1,3}\.\d{1,3}\.\d{1,3}\.)(\d{1,3})-(\d{1,3})$")


def host_of(value: str) -> str:
    """The host an entry or address names: from a URL, `host:port`, or a bare host. Lower case, no brackets."""
    text = value.strip()
    address = _address(text.strip("[]"))
    if address is not None:
        return str(address)
    parts = urlsplit(text if "://" in text else f"//{text}")
    host = (parts.hostname or text.split("/")[0]).lower()
    address = _address(host)
    return str(address) if address is not None else host


def port_of(value: str) -> int | None:
    text = value.strip()
    try:
        port = urlsplit(text if "://" in text else f"//{text}").port
    except ValueError:
        return None
    if port is not None:
        return port
    scheme = urlsplit(text).scheme if "://" in text else ""
    return {"http": 80, "https": 443}.get(scheme)


def _address(text: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(text)
    except ValueError:
        return None


def parse_entry(entry: str) -> tuple[str, Any]:
    """`(kind, value)` for one scope entry; ValueError when it is none of the forms.

    kinds: `cidr` (a network), `range` (first and last address), `ip`, `wildcard` (the suffix), `host`.
    """
    text = entry.strip().lower()
    if not text or any(ch.isspace() for ch in text):
        raise ValueError("empty or contains whitespace")
    if "://" in text:
        text = host_of(text)
    if "/" in text:
        try:
            return "cidr", ipaddress.ip_network(text, strict=False)
        except ValueError as exc:
            raise ValueError("malformed CIDR") from exc
    short = _RANGE_SHORT.match(text)
    if short:
        prefix, first, last = short.group(1), int(short.group(2)), int(short.group(3))
        low, high = _address(f"{prefix}{first}"), _address(f"{prefix}{last}")
        if low is None or high is None or first > last:
            raise ValueError("malformed range")
        return "range", (low, high)
    if "-" in text and text.count("-") == 1:
        left, right = text.split("-")
        low, high = _address(left), _address(right)
        if low is not None and high is not None:
            if low.version != high.version or int(low) > int(high):
                raise ValueError("malformed range")
            return "range", (low, high)
    address = _address(text.strip("[]"))
    if address is not None:
        return "ip", address
    if text.startswith("*."):
        suffix = text[2:]
        if _HOSTNAME.match(suffix):
            return "wildcard", suffix
        raise ValueError("malformed wildcard host")
    if _HOSTNAME.match(text):
        return "host", text
    raise ValueError("not an address, CIDR, range or host name")


def invalid_entries(entries: list[str]) -> list[str]:
    bad = []
    for entry in entries:
        try:
            parse_entry(entry)
        except ValueError:
            bad.append(entry)
    return bad


def covers(entry: str, host: str) -> bool | None:
    """Whether `entry` includes `host`: True, False, or None when it cannot be told without resolving a name."""
    kind, value = parse_entry(entry)
    host = host_of(host)
    address = _address(host)
    if kind == "host":
        return host == value if address is None else None
    if kind == "wildcard":
        if address is not None:
            return None
        return host == value or host.endswith("." + value)
    if address is None:
        return None
    if kind == "ip":
        return address == value
    if kind == "cidr":
        return address.version == value.version and address in value
    low, high = value
    return address.version == low.version and int(low) <= int(address) <= int(high)


def verdict(host: str, allowed: list[str], excluded: list[str]) -> str:
    """`excluded` (an exclusion names it), `allowed`, `outside` (something is allowed, nothing includes it), or `unknown` (there is no allow list, or a name could not be compared)."""
    if any(covers(entry, host) for entry in excluded if _valid(entry)):
        return "excluded"
    if not allowed:
        return "unknown"
    answers = [covers(entry, host) for entry in allowed if _valid(entry)]
    if any(answer is True for answer in answers):
        return "allowed"
    return "unknown" if any(answer is None for answer in answers) else "outside"


def _valid(entry: str) -> bool:
    try:
        parse_entry(entry)
        return True
    except ValueError:
        return False


def count_hosts(entries: list[str]) -> int:
    """How many addresses the entries name (Greenbone's "maximum number of hosts"): a CIDR or range counts its addresses, a name counts one."""
    total = 0
    for entry in entries:
        try:
            kind, value = parse_entry(entry)
        except ValueError:
            continue
        if kind == "cidr":
            total += value.num_addresses
        elif kind == "range":
            total += int(value[1]) - int(value[0]) + 1
        else:
            total += 1
    return min(total, MAX_HOSTS)


def parse_ports(text: str) -> list[tuple[int, int]]:
    """`80,443,8000-8100` as ranges; ValueError for anything else. An empty text is no restriction (an empty list)."""
    ranges: list[tuple[int, int]] = []
    for part in (piece.strip() for piece in text.split(",")):
        if not part:
            continue
        low_text, dash, high_text = part.partition("-")
        if not low_text.isdigit() or (dash and not high_text.isdigit()):
            raise ValueError(f"malformed port: {part}")
        low, high = int(low_text), int(high_text or low_text)
        if not (1 <= low <= high <= 65535):
            raise ValueError(f"port out of range: {part}")
        ranges.append((low, high))
    return ranges


def port_allowed(port: int, ranges: list[tuple[int, int]]) -> bool:
    return not ranges or any(low <= port <= high for low, high in ranges)


def port_count(ranges: list[tuple[int, int]]) -> int:
    return sum(high - low + 1 for low, high in ranges)


def _zone(name: str):
    if name in ("", "UTC") or ZoneInfo is None:
        return timezone.utc
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return None


def _clock(text: str) -> time | None:
    try:
        hour, minute = (int(piece) for piece in text.split(":"))
        return time(hour, minute)
    except (ValueError, TypeError):
        return None


def window_state(now: datetime, window: dict | None) -> dict[str, Any]:
    """Whether `now` is inside the agreed test window. `{"state": "open"|"closed"|"none"|"invalid", "local": "YYYY-MM-DD HH:MM", "next": ...}`.

    A window is days of the week (Monday is 0), a start and an end time and a time zone. No days means no restriction. An end earlier than
    the start is a window that runs past midnight: it belongs to the day it started on.
    """
    if not window or not window.get("days"):
        return {"state": "none"}
    zone = _zone(str(window.get("timezone") or "UTC"))
    start, end = _clock(str(window.get("start") or "00:00")), _clock(str(window.get("end") or "23:59"))
    if zone is None or start is None or end is None:
        return {"state": "invalid"}
    local = now.astimezone(zone)
    days = {int(day) for day in window["days"]}

    def inside(moment: datetime) -> bool:
        clock = moment.time().replace(second=0, microsecond=0)
        if start <= end:
            return moment.weekday() in days and start <= clock <= end
        if clock >= start:
            return moment.weekday() in days
        return (moment - timedelta(days=1)).weekday() in days and clock <= end

    state = "open" if inside(local) else "closed"
    result: dict[str, Any] = {"state": state, "local": local.strftime("%Y-%m-%d %H:%M")}
    if state == "closed":
        probe = local.replace(second=0, microsecond=0)
        for _ in range(8 * 24 * 60 // 15):
            probe += timedelta(minutes=15)
            if inside(probe):
                result["next"] = probe.strftime("%Y-%m-%d %H:%M")
                break
    return result
