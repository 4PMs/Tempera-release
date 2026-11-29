"""Read an operator-supplied DNS address inventory (no DNS queries)."""

import json
import re
from datetime import datetime
from ipaddress import ip_address
from pathlib import Path

from .assets import persist, persist_vm
from .paths import local_database, local_path
from .report import MEMBER_KINDS

_VM_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")

_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", re.ASCII | re.IGNORECASE)
_TIME = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)


def _unique_object(pairs):
    obj = dict(pairs)
    if len(pairs) != len(obj):
        raise ValueError("duplicate JSON key")
    return obj


def _fields(obj, expected):
    if not isinstance(obj, dict) or obj.keys() != expected:
        raise ValueError(f"expected exactly these fields: {sorted(expected)}")


def _id(value, field):
    if (
        not isinstance(value, str)
        or not value
        or value != value.strip()
        or not value.isprintable()
    ):
        raise ValueError(f"invalid {field}")
    return value


def _address(value):
    if not isinstance(value, str) or "%" in value:
        raise ValueError("expected IPv4 or unscoped IPv6 literal")
    return str(ip_address(value))


def _domain(value):
    if not isinstance(value, str):
        raise ValueError("expected domain string")  # noqa: TRY004 - invalid export field
    host = value.removesuffix(".")
    if (
        len(host) > 253
        or not all(_LABEL.fullmatch(label) for label in host.split("."))
        or host.split(".")[-1].isdigit()
    ):
        raise ValueError("invalid DNS hostname")
    return host.lower()


def _timestamp(time):
    if not isinstance(time, str) or not _TIME.fullmatch(time):
        raise ValueError("observed_at requires a timestamp with UTC offset")
    datetime.fromisoformat(time)  # Keep the validated source spelling unchanged.


def _observation(row, seed_key, source):
    _fields(row, {"record_id", "ip", "domain", "observed_at"})
    _id(row["record_id"], "record_id")
    if _address(row["ip"]) != seed_key:
        raise ValueError("DNS address does not match the explicit task seed")
    time = row["observed_at"]
    _timestamp(time)
    return dict(row, source_id=source, domain_key=_domain(row["domain"]))


def _vm_id(value, field):
    if not isinstance(value, str) or not _VM_ID.fullmatch(value):
        raise ValueError(f"invalid {field}: expected a safe ASCII identifier")


def import_vm_file(
    database: str | Path,
    vm_file: str | Path,
    *,
    task_id: str,
    seed_vm: str,
    propose_scope: bool = False,
) -> dict:
    """Pin one collector submission; no enumeration, inference, or scope grants."""
    _vm_id(task_id, "task_id")
    _vm_id(seed_vm, "seed_vm")
    if not isinstance(propose_scope, bool):
        raise TypeError("propose_scope must be boolean")
    database = local_database(database)
    data = json.loads(
        local_path(vm_file).read_text(encoding="utf-8"),
        object_pairs_hook=_unique_object,
    )
    if isinstance(data, dict):
        data.setdefault("complete_kinds", [])
    _fields(data, {"source_id", "vm_id", "records", "complete_kinds"})
    _vm_id(data["source_id"], "source_id")
    if data["vm_id"] != seed_vm:
        raise ValueError("snapshot VM does not match seed")
    complete = data["complete_kinds"]
    if (
        not isinstance(complete, list)
        or any(k not in MEMBER_KINDS for k in complete)
        or len(set(complete)) != len(complete)
    ):
        raise ValueError("expected unique, known complete_kinds")
    data["complete_kinds"] = sorted(complete)
    rows = data["records"]
    if not isinstance(rows, list):
        raise ValueError("expected records array")  # noqa: TRY004 - invalid export field
    seen = set()
    for row in rows:
        _fields(row, {"record_id", "vm_id", "kind", "identifier", "observed_at"})
        _vm_id(row["identifier"], "identifier")
        _vm_id(row["record_id"], "record_id")
        if row["record_id"] in seen:
            raise ValueError("duplicate VM source record_id")
        seen.add(row["record_id"])
        if row["vm_id"] != seed_vm or row["kind"] not in MEMBER_KINDS:
            raise ValueError("unexpected VM or member kind")
        when = row["observed_at"]
        if when is not None:
            _timestamp(when)
    rows.sort(key=lambda row: row["record_id"])
    return persist_vm(database, task_id, data, propose_scope)


def import_dns_file(
    database: str | Path, dns_file: str | Path, *, task_id: str, seed_ip: str
) -> dict:
    """Atomically attach this local DNS export to one IP seed; return its task report."""
    _id(task_id, "task_id")
    seed_key = _address(seed_ip)
    database = local_database(database)
    data = json.loads(
        local_path(dns_file).read_text(encoding="utf-8"),
        object_pairs_hook=_unique_object,
    )
    _fields(data, {"source_id", "records"})
    source = _id(data["source_id"], "source_id")
    if not isinstance(data["records"], list) or not data["records"]:
        raise ValueError("expected a nonempty records array")
    rows = []
    for index, row in enumerate(data["records"]):
        try:
            rows.append(_observation(row, seed_key, source))
        except ValueError as exc:
            raise ValueError(f"records[{index}]: {exc}") from exc
    return persist(database, task_id, seed_key, seed_ip, rows)
