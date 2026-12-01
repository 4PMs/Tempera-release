"""Interpret and validate model decisions without making model requests."""

import json
from dataclasses import dataclass

from tempera.roe_rs.core.decision_unit import DecisionUnit
from tempera.roe_rs.core.sensitive_type import SENSITIVE_TYPES

_ACTIONS = frozenset({"ALLOW", "REDACT", "UNCERTAIN"})
_RELATIONS = frozenset({"designated", "excluded", "public", "unknown"})
_FIELDS = frozenset({"unit_id", "action", "subject_relation", "roe_quote", "evidence"})


class JudgmentError(ValueError):
    """A model result cannot safely be applied to the supplied units."""


@dataclass(frozen=True, slots=True, repr=False)
class Judgment:
    unit_id: str
    action: str
    subject_relation: str
    roe_quote: str
    evidence: str
    sensitive_type: str = "unknown"


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise JudgmentError("model output contains duplicate JSON keys")
        result[key] = value
    return result


def _canonical_roe_quote(quote: str, roe_text: str) -> str:
    """Restore Markdown emphasis only when it maps to one exact ROE bullet."""
    if not quote or quote in roe_text:
        return quote
    matches = [
        line[2:] for line in roe_text.splitlines()
        if line.startswith("- ") and line[2:].replace("**", "") == quote
    ]
    return matches[0] if len(matches) == 1 else quote


def interpret(
    raw_text: str, roe_text: str, units: tuple[DecisionUnit, ...],
    *, require_grounding: bool = True,
) -> tuple[Judgment, ...]:
    """Require one grounded decision per unit and reject inconsistent IDs."""
    try:
        payload = json.loads(raw_text, object_pairs_hook=_unique_object)
    except (TypeError, json.JSONDecodeError) as exc:
        raise JudgmentError("model output is not valid JSON") from exc
    if not isinstance(payload, dict) or set(payload) != {"decisions"}:
        raise JudgmentError("model output has an invalid top-level shape")
    records = payload["decisions"]
    if not isinstance(records, list) or len(records) != len(units):
        raise JudgmentError("model output does not cover every unit")

    known = {unit.unit_id: unit for unit in units}
    if len(known) != len(units):
        raise JudgmentError("input units contain duplicate IDs")
    judgments: list[Judgment] = []
    seen: set[str] = set()
    for record in records:
        if (
            not isinstance(record, dict)
            or (set(record) != _FIELDS and set(record) != _FIELDS | {"sensitive_type"})
        ):
            raise JudgmentError("model decision has an invalid shape")
        if any(not isinstance(value, str) for value in record.values()):
            raise JudgmentError("model decision fields must be strings")
        unit_id = record["unit_id"]
        if unit_id not in known or unit_id in seen:
            raise JudgmentError("model decision has an unknown or duplicate unit ID")
        seen.add(unit_id)
        action = record["action"]
        relation = record["subject_relation"]
        quote = _canonical_roe_quote(record["roe_quote"], roe_text)
        evidence = record["evidence"]
        sensitive_type = record.get("sensitive_type", "unknown")
        if action not in _ACTIONS or relation not in _RELATIONS:
            raise JudgmentError("model decision has an invalid action or relation")
        if sensitive_type not in SENSITIVE_TYPES:
            raise JudgmentError("model decision has an invalid sensitive type")
        if require_grounding and not evidence.strip():
            raise JudgmentError("model decision has no explanation")
        if require_grounding and action != "UNCERTAIN" and (not quote.strip() or quote not in roe_text):
            raise JudgmentError("model decision is not grounded in the ROE")
        if quote and quote not in roe_text:
            raise JudgmentError("model decision quotes text outside the ROE")
        judgments.append(Judgment(unit_id, action, relation, quote, evidence, sensitive_type))

    return tuple(judgments)

