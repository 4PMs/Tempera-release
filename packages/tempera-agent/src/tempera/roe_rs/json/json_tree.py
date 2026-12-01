"""Ordered JSON object traversal and duplicate-preserving serialization."""

import json
from collections import Counter, defaultdict
from collections.abc import Iterator

from tempera.roe_rs.core.decision_unit import JsonMember, JsonObject


def _escape(part: str) -> str:
    return part.replace("~", "~0").replace("/", "~1")


def object_members(value: JsonObject | dict[str, object]) -> tuple[JsonMember, ...]:
    if isinstance(value, JsonObject):
        return value.members
    return tuple(JsonMember(key, child) for key, child in value.items())


def iter_member_paths(
    value: JsonObject | dict[str, object], pointer: str
) -> Iterator[tuple[JsonMember, str]]:
    """Add an occurrence suffix only where a JSON name is duplicated."""
    members = object_members(value)
    counts = Counter(member.key for member in members)
    seen: defaultdict[str, int] = defaultdict(int)
    for member in members:
        occurrence = seen[member.key]
        seen[member.key] += 1
        segment = _escape(member.key)
        if counts[member.key] > 1:
            # ~d cannot occur in an escaped source key (~ itself becomes ~0).
            segment += f"~d{occurrence}"
        yield member, f"{pointer}/{segment}"


def serialize_json(value: object) -> bytes:
    """Emit every object member, including repeated names, in source order."""
    if isinstance(value, (JsonObject, dict)):
        members = object_members(value)
        return b"{" + b",".join(
            json.dumps(member.key, ensure_ascii=False).encode("utf-8")
            + b":"
            + serialize_json(member.value)
            for member in members
        ) + b"}"
    if isinstance(value, list):
        return b"[" + b",".join(serialize_json(child) for child in value) + b"]"
    return json.dumps(
        value, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")
