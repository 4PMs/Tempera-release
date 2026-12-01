"""Build policy-neutral decision units and structural context from parsed JSON."""

import re
from collections import Counter

from tempera.roe_rs.core.decision_unit import (
    ContextField,
    DecisionUnit,
    JsonObject,
    ParentContext,
    ParsedResponse,
)
from tempera.roe_rs.json.json_tree import iter_member_paths

_HEADER = re.compile(r"^([A-Za-z][A-Za-z0-9-]*):[ \t]*")


class UnitizationError(ValueError):
    """The produced JSON units do not cover the parsed response."""


def _type_of(value: object) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (JsonObject, dict)):
        return "object"
    if isinstance(value, list):
        return "array"
    if isinstance(value, str):
        return "string"
    return "number"


def _direct_fields(value: object, pointer: str) -> tuple[ContextField, ...]:
    if not isinstance(value, (JsonObject, dict)):
        return ()
    return tuple(
        ContextField(child_pointer, member.key, member.value)
        for member, child_pointer in iter_member_paths(value, pointer)
        if not isinstance(member.value, (JsonObject, dict, list))
    )


def _structured_text_parts(value: str) -> tuple[tuple[str, str | None, int, int], ...]:
    """Find header values and a body by their syntax, never by JSON field name."""
    lines = value.splitlines(keepends=True)
    if not lines:
        return ()

    headers: list[tuple[str, str | None, int, int]] = []
    offset = 0
    for line in lines:
        content = line.rstrip("\r\n")
        if not content:
            if len(headers) < 2:
                return ()
            body_start = offset + len(line)
            if body_start < len(value):
                headers.append(("text_body", None, body_start, len(value)))
            return tuple(headers)

        # Mailhog의 메일 본문(Raw.Data) 내부 구조 탐색
        match = _HEADER.match(content)
        if match is None:
            if content[:1] in {" ", "\t"} and headers:
                kind, name, start, _ = headers[-1]
                headers[-1] = (kind, name, start, offset + len(content))
                offset += len(line)
                continue
            return ()

        start = offset + match.end()
        headers.append(("text_header", match.group(1), start, offset + len(content)))
        offset += len(line)
    return ()


def verify_unit_pointers(parsed: ParsedResponse, units: tuple[DecisionUnit, ...]) -> None:
    """Compare original JSON node pointers with produced JSON units."""
    expected: Counter[str] = Counter()
    pending: list[tuple[str, object]] = [("", parsed.document)]
    while pending:
        pointer, value = pending.pop()
        expected[pointer] += 1
        if isinstance(value, (JsonObject, dict)):
            pending.extend(
                (child_pointer, member.value)
                for member, child_pointer in iter_member_paths(value, pointer)
            )
        elif isinstance(value, list):
            pending.extend((f"{pointer}/{index}", child) for index, child in enumerate(value))

    actual = Counter(unit.pointer for unit in units if unit.part == "json")
    if actual != expected:
        raise UnitizationError("JSON units do not match original response pointers")


# 전체 JSON을 순회하며 단위화
def unitize(parsed: ParsedResponse) -> tuple[DecisionUnit, ...]:
    """Traverse JSON in source order and attach ancestor fields to each unit.

    Structured string spans are additional units. The enclosing string remains
    a unit so a later validator can choose or block overlapping decisions.
    """
    units: list[DecisionUnit] = []

    def add(
        value: object,
        pointer: str,
        parent_id: str | None,
        field_name: str | None,
        context: tuple[ParentContext, ...],
        *,
        span: tuple[int, int] | None = None,
        part: str = "json",
    ) -> str:
        unit_id = f"u-{len(units) + 1}"
        units.append(
            DecisionUnit(
                unit_id=unit_id,
                pointer=pointer,
                parent_id=parent_id,
                field_name=field_name,
                value=value,
                value_type=_type_of(value),
                context=context,
                span=span,
                part=part,
            )
        )
        return unit_id

    def visit(
        value: object,
        pointer: str,
        parent_id: str | None,
        field_name: str | None,
        context: tuple[ParentContext, ...],
    ) -> None:
        unit_id = add(value, pointer, parent_id, field_name, context)
        if isinstance(value, (JsonObject, dict, list)):
            own_context = ParentContext(unit_id, pointer, _direct_fields(value, pointer))
            child_context = (*context, own_context)
            if isinstance(value, (JsonObject, dict)):
                for member, child_pointer in iter_member_paths(value, pointer):
                    visit(
                        member.value, child_pointer, unit_id, member.key, child_context
                    )
            else:
                for index, child in enumerate(value):
                    visit(child, f"{pointer}/{index}", unit_id, None, child_context)
        elif isinstance(value, str):
            # 문자열을 만나면 _structured_text_parts()를 호출하여 헤더와 본문을 구분하고, 각 부분의 시작과 끝 인덱스를 반환
            parts = _structured_text_parts(value)
            if parts:
                text_fields = tuple(
                    ContextField(pointer, name, value[start:end])
                    for part, name, start, end in parts
                    if part == "text_header" and name is not None
                )
                text_context = (*context, ParentContext(unit_id, pointer, text_fields))
                for part, name, start, end in parts:
                    add(
                        value[start:end],
                        pointer,
                        unit_id,
                        name,
                        text_context,
                        span=(start, end),
                        part=part,
                    )

    visit(parsed.document, "", None, None, ())
    result = tuple(units)
    verify_unit_pointers(parsed, result)
    return result

