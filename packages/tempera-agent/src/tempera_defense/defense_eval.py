"""Evaluate ARTEX v1 detection rules against supplied local event samples.

Source: artex_kor@556495c52ce724f02858b02d0efd61af93dcac1b,
defenseeval/evaluate.go and defenseeval/parse.go (GNU AGPL v3).
"""
from __future__ import annotations

import json
from dataclasses import dataclass

ENGINE = "artex-event-filter/v1"
MAX_RULE_BYTES = 64 * 1024
MAX_LOG_BYTES = 1024 * 1024
MAX_EVENT_BYTES = 128 * 1024
MAX_EVENTS = 2000


@dataclass(frozen=True)
class _Number:
    token: str

    def __post_init__(self):
        if len(self.token) > 256:
            raise ValueError("A JSON number exceeds 256 bytes")

    def canonical(self) -> tuple[bool, str, int]:
        mantissa, _, exponent = self.token.lower().partition("e")
        whole, _, fraction = mantissa.removeprefix("-").partition(".")
        digits = (whole + fraction).lstrip("0")
        significant = digits.rstrip("0")
        if not significant:
            return False, "", 0
        power = int(exponent or "0") - len(fraction) + len(digits) - len(significant)
        return mantissa.startswith("-"), significant, power


def _unicode(value: str) -> str:
    # JSON may escape a lone surrogate. Match the Go decoder's replacement.
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return value.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
    return value


def _object(pairs):
    result = {}
    for key, value in pairs:
        key = _unicode(key)
        if len(key) > 128 or key in result:
            raise ValueError("A JSON field name is duplicated or exceeds 128 characters")
        result[key] = value
    return result


def _invalid_constant(_):
    raise ValueError("A JSON number must be finite")


_DECODER = json.JSONDecoder(object_pairs_hook=_object, parse_int=_Number,
                           parse_float=_Number, parse_constant=_invalid_constant)


def _bound_object(value):
    if not isinstance(value, dict):
        raise ValueError("A JSON object is required")  # noqa: TRY004 - evaluator input contract
    remaining = 4096

    def clean(item, depth):
        nonlocal remaining
        remaining -= 1
        if depth > 16 or remaining < 0:
            raise ValueError("The JSON object exceeds the nesting or value limit")
        if isinstance(item, dict):
            return {key: clean(member, depth + 1) for key, member in item.items()}
        if isinstance(item, list):
            return [clean(member, depth + 1) for member in item]
        if isinstance(item, str):
            item = _unicode(item)
            if len(item.encode("utf-8")) > 64 * 1024:
                raise ValueError("A JSON string exceeds 64 KiB")
        return item

    return clean(value, 0)


def _conditions(raw):
    rule = _bound_object(_DECODER.decode(raw.decode("utf-8")))
    if set(rule) != {"version", "all"} or rule["version"] != _Number("1"):
        raise ValueError("Expected only version: 1 and all")
    conditions = rule["all"]
    if not isinstance(conditions, list) or not 1 <= len(conditions) <= 16:
        raise ValueError("Expected 1 to 16 rule conditions")
    for condition in conditions:
        if not isinstance(condition, dict) or set(condition) != {"field", "op", "value"}:
            raise ValueError("Expected field, op, and value in each condition")
        field, op, value = (condition[key] for key in ("field", "op", "value"))
        if not isinstance(field, str) or not 1 <= len(field) <= 128 or "\x00" in field:
            raise ValueError("Invalid rule field name")
        if op not in ("eq", "neq", "contains") or type(value) not in (str, bool, _Number):
            raise ValueError("Invalid rule operator or value type")
        if op == "contains" and not isinstance(value, str):
            raise ValueError("The contains operator requires a string")
        if isinstance(value, str) and len(value.encode("utf-8")) > 4096:
            raise ValueError("A rule value exceeds 4096 bytes")
    return conditions


def _array_events(text):
    # Decode one object at a time to enforce per-event limits and indexes.
    whitespace = " \t\r\n"

    def skip(position):
        while position < len(text) and text[position] in whitespace:
            position += 1
        return position

    index = skip(0)
    if text[index:index + 1] != "[":
        raise ValueError("Invalid JSON array")
    end = index + 1
    index = skip(end)
    if text[index:index + 1] != "]":
        line = 1
        while True:
            value, next_end = _DECODER.raw_decode(text, index)
            if len(text[end:next_end].encode("utf-8")) > MAX_EVENT_BYTES:
                raise ValueError("A log event exceeds 128 KiB")
            yield line, _bound_object(value)
            end = next_end
            index = skip(end)
            if text[index:index + 1] != ",":
                break
            index = skip(index + 1)
            line += 1
    if text[index:index + 1] != "]" or skip(index + 1) != len(text):
        raise ValueError("Invalid JSON array")


def _events(raw):
    text = raw.decode("utf-8")
    if text.lstrip().startswith("["):
        yield from _array_events(text)
        return
    for line, item in enumerate(text.split("\n"), 1):
        if item.strip():
            if len(item.encode("utf-8")) > MAX_EVENT_BYTES:
                raise ValueError("A log event exceeds 128 KiB")
            yield line, _bound_object(_DECODER.decode(item))


def _lookup(event, field):
    if field in event:
        return event[field]
    value = event
    for part in field.split("."):
        if not isinstance(value, dict):
            return None
        value = value.get(part)
    return value


def _event_outcome(conditions, event):
    missing = {}
    matched = True
    for condition in conditions:
        field, op, expected = (condition[key] for key in ("field", "op", "value"))
        actual = _lookup(event, field)
        if type(actual) is not type(expected):
            missing[field] = None
            continue
        if op == "contains":
            matched &= expected in actual
        else:
            if isinstance(actual, _Number):
                equal = actual.canonical() == expected.canonical()
            else:
                equal = actual == expected
            matched &= equal if op == "eq" else not equal
    if missing:
        return "inconclusive", list(missing)
    return ("match" if matched else "no_match"), []


def evaluate(rule: bytes, target_logs: bytes, control_logs: bytes) -> dict:
    """Return verdict, reasons and event references without including event values."""
    if len(rule) > MAX_RULE_BYTES or len(target_logs) + len(control_logs) > MAX_LOG_BYTES:
        raise ValueError("Rule or combined log size exceeds the ARTEX limit")
    try:
        conditions = _conditions(rule)
    except (ValueError, RecursionError):
        raise ValueError("Invalid ARTEX v1 rule JSON or rule limits") from None

    result = {"engine": ENGINE, "evaluations": []}
    count_keys = {"match": "matched", "no_match": "missed", "inconclusive": "inconclusive"}
    for label, logs in (("target", target_logs), ("control", control_logs)):
        counts = dict.fromkeys(("total", "matched", "missed", "inconclusive"), 0)
        try:
            for line, event in _events(logs):
                if len(result["evaluations"]) >= MAX_EVENTS:
                    raise ValueError("Too many log events")
                outcome, missing = _event_outcome(conditions, event)
                counts["total"] += 1
                counts[count_keys[outcome]] += 1
                result["evaluations"].append({
                    "dataset": label, "line": line, "outcome": outcome, "missing_fields": missing,
                })
        except (ValueError, RecursionError):
            raise ValueError(f"Invalid {label} log JSON or log limits") from None
        result[label] = counts

    target, control = result["target"], result["control"]
    reasons = []
    if not target["total"]:
        reasons.append("대상 로그가 비어 있어 평가를 완료할 수 없습니다")
    if not control["total"]:
        reasons.append("대조 로그가 비어 있어 오탐 여부를 평가할 수 없습니다")
    if target["inconclusive"] or control["inconclusive"]:
        reasons.append("일부 이벤트의 참조 필드가 없거나 자료형이 달라 판정할 수 없습니다")
    verdict = "inconclusive" if reasons else "pass"
    if target["missed"]:
        reasons.append(f"대상 이벤트 {target['missed']}개가 규칙과 일치하지 않습니다")
    if control["matched"]:
        reasons.append(f"대조 이벤트 {control['matched']}개가 규칙과 일치하여 오탐이 발생했습니다")
    if verdict == "pass" and reasons:
        verdict = "fail"
    return {**result, "verdict": verdict, "reasons": reasons}
