"""Apply validated decisions to a parsed JSON response without mutating it."""

from collections import defaultdict

from tempera.roe_rs.core.decision_unit import (
    DecisionUnit,
    JsonMember,
    JsonObject,
    ParsedResponse,
)
from tempera.roe_rs.core.judge import Judgment
from tempera.roe_rs.json.json_tree import iter_member_paths, serialize_json
from tempera.roe_rs.json.json_units import verify_unit_pointers

REDACTED = "[REDACTED]"


class MaskError(ValueError):
    """The decisions cannot be applied without risking an unfiltered response."""


class UncertainDecision(MaskError):
    """A valid abstention requires a blocked response, not an internal-error label."""


def _mask_text(
    source: str, parts: list[DecisionUnit], decisions: dict[str, Judgment], restricted: bool
) -> str:
    if any(part.span is None for part in parts):
        raise MaskError("text part has no source span")
    cursor = 0
    output: list[str] = []
    for part in sorted(parts, key=lambda item: item.span[0]):
        start, end = part.span
        if start < cursor or end < start or end > len(source) or source[start:end] != part.value:
            raise MaskError("text part does not match its source")
        output.append(source[cursor:start])
        decision = decisions[part.unit_id]
        allowed = decision.action == "ALLOW" and (
            not restricted or decision.subject_relation in {"designated", "public"}
        )
        output.append(source[start:end] if allowed else REDACTED)
        cursor = end
    output.append(source[cursor:])
    return "".join(output)


def mask_response(
    parsed: ParsedResponse,
    units: tuple[DecisionUnit, ...],
    judgments: tuple[Judgment, ...],
) -> bytes:
    """Return reconstructed JSON bytes, or raise before any response is sent."""
    verify_unit_pointers(parsed, units)
    by_id = {unit.unit_id: unit for unit in units}
    decisions = {item.unit_id: item for item in judgments}
    if len(by_id) != len(units) or len(decisions) != len(judgments) or set(decisions) != set(by_id):
        raise MaskError("decisions do not cover the supplied units exactly")
    json_units = {unit.pointer: unit for unit in units if unit.part == "json"}
    typed_values = parsed.format == "json"
    text_parts: dict[str, list[DecisionUnit]] = defaultdict(list)
    for unit in units:
        if unit.part != "json":
            text_parts[unit.pointer].append(unit)
        action = decisions[unit.unit_id].action
        if action not in {"ALLOW", "REDACT", "UNCERTAIN"}:
            raise MaskError("decision has an invalid action")

    mixed_ancestors: set[str] = set()
    for unit in units:
        decision = decisions[unit.unit_id]
        if decision.action == "ALLOW" and decision.subject_relation in {"designated", "public"}:
            parent_id = unit.parent_id
            while parent_id is not None:
                mixed_ancestors.add(parent_id)
                parent_id = by_id[parent_id].parent_id

    for unit in units:
        action = decisions[unit.unit_id].action
        if action == "UNCERTAIN":
            parent_id = unit.parent_id
            while parent_id is not None and (
                decisions[parent_id].action != "REDACT" or parent_id in mixed_ancestors
            ):
                parent_id = by_id[parent_id].parent_id
            if parent_id is None:
                raise UncertainDecision("an uncertain decision cannot be forwarded")

    def redacted_value(pointer: str, has_key: bool) -> str:
        if not typed_values or not has_key:
            return REDACTED
        unit = json_units[pointer]
        sensitive_type = decisions[unit.unit_id].sensitive_type
        label = sensitive_type if sensitive_type != "unknown" else unit.value_type
        return f"[REDACTED:{label.upper()}]"

    def redact_tree(value: object, pointer: str, has_key: bool) -> object:
        if isinstance(value, (JsonObject, dict)):
            return JsonObject(tuple(
                JsonMember(member.key, redact_tree(member.value, child_pointer, True))
                for member, child_pointer in iter_member_paths(value, pointer)
            ))
        if isinstance(value, list):
            return [
                redact_tree(child, f"{pointer}/{index}", has_key)
                for index, child in enumerate(value)
            ]
        return redacted_value(pointer, has_key)

    def transform(
        value: object, pointer: str, restricted: bool = False, has_key: bool = False
    ) -> object:
        unit = json_units[pointer]
        decision = decisions[unit.unit_id]
        action = decision.action
        if action == "REDACT" and unit.unit_id not in mixed_ancestors:
            return redact_tree(value, pointer, has_key)
        restricted = restricted or action == "REDACT"
        if (
            restricted and action == "ALLOW"
            and decision.subject_relation not in {"designated", "public"}
            and unit.unit_id not in mixed_ancestors
        ):
            return redact_tree(value, pointer, has_key)
        if isinstance(value, (JsonObject, dict)):
            return JsonObject(
                tuple(
                    JsonMember(
                        member.key,
                        transform(member.value, child_pointer, restricted, True),
                    )
                    for member, child_pointer in iter_member_paths(value, pointer)
                )
            )
        if isinstance(value, list):
            return [
                transform(child, f"{pointer}/{index}", restricted, has_key)
                for index, child in enumerate(value)
            ]
        if isinstance(value, str):
            return _mask_text(value, text_parts[pointer], decisions, restricted)
        return value

    result = transform(parsed.document, "")
    try:
        body = serialize_json(result)
    except (TypeError, ValueError, UnicodeError, RecursionError) as exc:
        raise MaskError("masked response is not valid JSON") from exc
    return body

