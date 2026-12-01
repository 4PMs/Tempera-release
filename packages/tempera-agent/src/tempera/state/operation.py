"""Immutable operation metadata, not an action source or an execution policy."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime
from ipaddress import ip_address
from typing import Any, NamedTuple

from tempera.evidence.envelope import EvidenceRef


def _fields(obj, required, optional=()):
    if (
        not isinstance(obj, dict)
        or required - obj.keys()
        or obj.keys() - required - set(optional)
    ):
        raise ValueError("invalid operation metadata fields")


def _text(value, field):
    if type(value) is not str or not value.strip() or not value.isprintable():
        raise ValueError(f"invalid {field}")
    return value


def _items(obj, key):
    if not isinstance(obj.get(key), list):
        raise ValueError(f"expected a list for {key}")  # noqa: TRY004 - schema error
    return obj[key]


def _deadline(approval) -> datetime | None:
    if "deadline_at" not in approval:
        return None
    value = _text(approval["deadline_at"], "deadline_at")
    if not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|\+00:00)",
        value,
    ):
        raise ValueError("deadline_at must be an ISO timestamp in UTC")
    return datetime.fromisoformat(value)


def _verified_report(report, approved_ref):
    if not isinstance(report, dict):
        raise ValueError("expected a stage 3 report")  # noqa: TRY004 - schema error
    payload = dict(report)
    supplied_ref = payload.pop("report_ref", None)
    if type(payload.get("version")) is not int or payload["version"] != 1:
        raise ValueError("unsupported report version")
    # This is the v1 producer's canonical encoding (including ASCII escaping).
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("ascii")
    expected = EvidenceRef(
        "tempera_recon", "pre_assessment_report", hashlib.sha256(encoded).hexdigest()
    )
    if supplied_ref != expected.to_dict() or approved_ref != expected.to_dict():
        raise ValueError("report does not match its approved reference")
    # Project the exact bytes verified, not the caller's mutable nested objects.
    return json.loads(encoded), expected


class _Asset(NamedTuple):
    kind: str
    identifier: str


_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
VM_MEMBER_KINDS = ("guest_os", "app", "service", "container")
_VM_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")


def _vm_id(value):
    if not isinstance(value, str) or not _VM_ID.fullmatch(value):
        raise ValueError("invalid VM inventory identifier")
    return value


# Deliberately smaller than the URL grammar. Never unquote or normalize an approval.
_ENDPOINT = re.compile(
    r"https?://(?P<host>\[[0-9a-f:.]+\]|[a-z0-9.-]+)(?::(?P<port>[1-9][0-9]{0,4}))?"
    r"(?P<path>/[a-zA-Z0-9._~/-]*)"
)


def _asset(raw):
    _fields(raw, {"kind", "identifier"})
    kind, name = raw["kind"], _text(raw["identifier"], "asset identifier")
    if kind in ("vm", *VM_MEMBER_KINDS):
        return _Asset(kind, _vm_id(name))
    if kind == "ip" and "%" not in name and str(ip_address(name)) == name:
        return _Asset(kind, name)
    labels = name.split(".")
    if (
        kind == "domain"
        and len(name) <= 253
        and not labels[-1].isdigit()
        and all(_LABEL.fullmatch(label) for label in labels)
    ):
        return _Asset(kind, name)
    raise ValueError("expected a canonical stage 3 asset key")


def _inventory(report):
    initial = report.get("initial_target")
    seed = _asset(initial.get("key") if isinstance(initial, dict) else None)
    items = _items(report, "assets")
    keys = frozenset(_asset(item) for item in items)
    if seed not in keys or len(keys) != len(items):
        raise ValueError("invalid seed or duplicate inventory key")
    if seed.kind == "vm":
        if any(key != seed and key.kind not in VM_MEMBER_KINDS for key in keys):
            raise ValueError("mixed VM inventory")
    elif seed.kind != "ip" or any(key.kind not in ("domain", "ip") for key in keys):
        raise ValueError("invalid DNS inventory")
    return seed, keys


def _candidate(raw, inventory):
    _fields(raw, {"key", "approval_required"})
    key = _asset(raw["key"])
    if raw["approval_required"] is not True or key not in inventory:
        raise ValueError("invalid candidate metadata")
    return key


def _read(raw, approved_assets):
    _fields(raw, {"method", "url"})
    method, url = _text(raw["method"], "method"), _text(raw["url"], "url")
    match = _ENDPOINT.fullmatch(url)
    if method not in ("GET", "HEAD") or not match:
        raise ValueError("expected an exact GET or HEAD endpoint")
    host, port, path = match.group("host", "port", "path")
    if (
        (port and int(port) > 65535)
        or "//" in path
        or {".", ".."}.intersection(path.split("/"))
    ):
        raise ValueError("ambiguous endpoint port or path")
    if host.startswith("["):
        if ":" not in host:
            raise ValueError("brackets require an IPv6 address")
        key = _Asset("ip", host[1:-1])
    else:
        # Some clients interpret hexadecimal, octal and abbreviated hosts as IPv4.
        # Only canonical IP keys may match a numeric-looking hostname.
        numeric = re.fullmatch(r"[0-9]+|0x[0-9a-f]*", host.rsplit(".", 1)[-1])
        key = _Asset("ip" if numeric else "domain", host)
    if key not in approved_assets:
        raise ValueError("endpoint is not on an explicitly approved asset")
    return method, url


@dataclass(frozen=True, slots=True, init=False)
class OperationPlan:
    """Snapshot of trusted operator approval, not authorization inferred from recon.

    Approved VM inventory keys are metadata, never network endpoints.
    For artifact-only review, approve individual artifact refs instead.
    """

    goal: str
    constraints: tuple[str, ...]
    report_ref: EvidenceRef
    report_version: int
    deadline_at: datetime | None
    approval_id: str
    assets: tuple[_Asset, ...]
    http_reads: tuple[tuple[str, str], ...]
    artifact_refs: tuple[EvidenceRef, ...]
    candidates: tuple[_Asset, ...]

    @classmethod
    def from_inputs(
        cls, *, template: dict, pre_report: dict, approval: dict
    ) -> OperationPlan:
        """Pin a report and a separate, trusted operator approval at operation start."""
        return cls(template=template, pre_report=pre_report, approval=approval)

    def __init__(self, *, template: dict, pre_report: dict, approval: dict):
        _fields(template, {"goal", "constraints"})
        _fields(
            approval,
            {
                "decision",
                "approval_id",
                "report_ref",
                "assets",
                "http_reads",
                "artifacts",
            },
            {"deadline_at"},
        )
        if approval["decision"] != "approved":
            raise ValueError("explicit operator approval required")
        pre_report, report_ref = _verified_report(pre_report, approval["report_ref"])
        object.__setattr__(self, "goal", _text(template["goal"], "goal"))
        object.__setattr__(
            self,
            "constraints",
            tuple(_text(s, "constraint") for s in _items(template, "constraints")),
        )
        object.__setattr__(self, "report_ref", report_ref)
        object.__setattr__(self, "report_version", pre_report["version"])
        object.__setattr__(
            self, "approval_id", _text(approval["approval_id"], "approval_id")
        )
        object.__setattr__(self, "deadline_at", _deadline(approval))
        seed, inventory = _inventory(pre_report)
        if seed.kind == "vm" and _items(approval, "http_reads"):
            raise ValueError("VM inventory cannot approve HTTP reads")
        assets = tuple(_asset(item) for item in _items(approval, "assets"))
        approved_assets = frozenset(assets)
        if not approved_assets <= inventory:
            raise ValueError("approved asset outside the referenced report")
        object.__setattr__(self, "assets", assets)
        object.__setattr__(
            self,
            "http_reads",
            tuple(
                _read(item, approved_assets) for item in _items(approval, "http_reads")
            ),
        )
        object.__setattr__(
            self,
            "artifact_refs",
            tuple(EvidenceRef.from_dict(ref) for ref in _items(approval, "artifacts")),
        )
        object.__setattr__(
            self,
            "candidates",
            tuple(
                _candidate(item, inventory) for item in _items(pre_report, "candidates")
            ),
        )

    def allows_http(self, method: str, url: str) -> bool:
        # Membership only: no default methods, same-origin fallbacks or path prefixes.
        return (
            type(method) is str
            and type(url) is str
            and (method, url) in self.http_reads
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            **(
                {"deadline_at": self.deadline_at.isoformat()}
                if self.deadline_at is not None
                else {}
            ),
            "goal": self.goal,
            "constraints": list(self.constraints),
            "report_ref": self.report_ref.to_dict(),
            "report_version": self.report_version,
            "approval_id": self.approval_id,
            "assets": [asset._asdict() for asset in self.assets],
            "http_reads": [
                {"method": method, "url": url} for method, url in self.http_reads
            ],
            "artifacts": [ref.to_dict() for ref in self.artifact_refs],
            "candidates": [
                {"key": asset._asdict(), "approval_required": True}
                for asset in self.candidates
            ],
        }
