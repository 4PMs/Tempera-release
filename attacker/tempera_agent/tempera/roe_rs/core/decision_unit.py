"""Format-neutral observations and model decision units."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True, repr=False)
class JsonMember:
    key: str
    value: object


@dataclass(frozen=True, slots=True, repr=False)
class JsonObject:
    """An object whose member order and duplicate names remain observable."""

    members: tuple[JsonMember, ...]


@dataclass(frozen=True, slots=True, repr=False)
class ParsedResponse:
    source_body: bytes
    document: object
    format: str = "json"


@dataclass(frozen=True, slots=True, repr=False)
class ContextField:
    pointer: str
    name: str
    value: object


@dataclass(frozen=True, slots=True, repr=False)
class ParentContext:
    unit_id: str
    pointer: str
    fields: tuple[ContextField, ...]


@dataclass(frozen=True, slots=True, repr=False)
class DecisionUnit:
    unit_id: str
    pointer: str
    parent_id: str | None
    field_name: str | None
    value: object
    value_type: str
    context: tuple[ParentContext, ...]
    span: tuple[int, int] | None = None
    part: str = "json"
