"""Vendor-neutral asset and relationship keys emitted by Recon collectors."""

from __future__ import annotations

import re

_KIND = re.compile(r"[a-z][a-z0-9_]{0,63}")


def asset_key(value: object) -> dict[str, str]:
    if not isinstance(value, dict) or set(value) != {"kind", "identifier"}:
        raise ValueError("collector asset must have kind and identifier")
    kind, identifier = value["kind"], value["identifier"]
    if not isinstance(kind, str) or not _KIND.fullmatch(kind):
        raise ValueError("invalid collector asset kind")
    if (not isinstance(identifier, str) or not 1 <= len(identifier) <= 512
            or not identifier.isprintable()):
        raise ValueError("invalid collector asset identifier")
    return {"kind": kind, "identifier": identifier}


def source_name(value: object) -> str:
    if not isinstance(value, str) or not _KIND.fullmatch(value):
        raise ValueError("invalid collector source")
    return value


def relation_kind(value: object) -> str:
    if not isinstance(value, str) or not _KIND.fullmatch(value):
        raise ValueError("invalid collector relationship kind")
    return value


def inventory_coverage(kind: object, details: object) -> dict:
    if not isinstance(kind, str) or not _KIND.fullmatch(kind):
        raise ValueError("invalid inventory coverage kind")
    if not isinstance(details, dict):
        raise TypeError("invalid inventory coverage details")
    source = source_name(details.get("source"))
    scope = details.get("scope")
    if not isinstance(scope, str) or not 1 <= len(scope) <= 512 or not scope.isprintable():
        raise ValueError("invalid inventory coverage scope")
    complete = details.get("complete")
    if type(complete) is not bool:
        raise ValueError("inventory coverage complete must be boolean")
    count = details.get("observed_count")
    if type(count) is not int or not 0 <= count <= 1_000_000:
        raise ValueError("invalid inventory coverage count")
    status = details.get("status")
    if not isinstance(status, str) or not _KIND.fullmatch(status):
        raise ValueError("invalid inventory coverage status")
    if complete and status != "complete":
        raise ValueError("complete inventory coverage requires complete status")
    return {"asset_kind": kind, "source": source, "scope": scope,
            "complete": complete, "observed_count": count, "status": status}
