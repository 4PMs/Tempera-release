"""Offline held-out comparison port of ARTEX closedloop/evaluate.go.

This evaluator never runs an attack, deploys a rule or calls a SIEM.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime

ENGINE = "aegis-exact-contains-v1"
_RESERVED = {"label", "event_id", "ground_truth", "occurred_at",
             "baseline_alert_at", "candidate_alert_at"}


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON field")
        result[key] = value
    return result


def _hash(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _scalar(value):
    if type(value) is bool:
        return "true" if value else "false"
    if isinstance(value, str):
        return value
    if type(value) in (int, float):
        return str(value)
    raise ValueError("event field must be scalar")


def _timestamp(value: str) -> datetime | None:
    if not value:
        return None
    if not isinstance(value, str):
        raise TypeError("event timestamps must be RFC3339")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise ValueError("event timestamps must be RFC3339") from None
    if parsed.tzinfo is None:
        raise ValueError("event timestamps must include a timezone")
    return parsed


def _content_hash(event: dict) -> str:
    fields = {key: _scalar(value) for key, value in event["fields"].items()}
    return _hash(json.dumps(fields, sort_keys=True, ensure_ascii=False,
                            separators=(",", ":")).encode("utf-8"))


def parse_dataset(raw: str) -> dict:
    if not isinstance(raw, str) or not raw or len(raw.encode("utf-8")) > 2 << 20:
        raise ValueError("dataset must be nonempty UTF-8 JSONL within 2 MiB")
    events = []
    ids, contents = set(), set()
    for line_number, line in enumerate(raw.lstrip("\ufeff").splitlines(), 1):
        if not line.strip():
            continue
        if len(line.encode("utf-8")) > 64 << 10 or len(events) >= 1000:
            raise ValueError("dataset line or event limit exceeded")
        try:
            event = json.loads(line, object_pairs_hook=_unique_pairs)
        except (ValueError, TypeError):
            raise ValueError(f"invalid dataset event at line {line_number}") from None
        if not isinstance(event, dict) or set(event) - {
                "event_id", "label", "fields", "occurred_at", "baseline_alert_at",
                "candidate_alert_at"}:
            raise ValueError("invalid dataset event fields")
        event_id = event.get("event_id")
        if (not isinstance(event_id, str) or not 1 <= len(event_id.encode("utf-8")) <= 128
                or event_id != event_id.strip() or event_id in ids):
            raise ValueError("invalid or duplicate event_id")
        if event.get("label") not in ("attack", "benign"):
            raise ValueError("event label must be attack or benign")
        fields = event.get("fields")
        if not isinstance(fields, dict) or not 1 <= len(fields) <= 64:
            raise ValueError("event fields must contain 1 to 64 scalar values")
        for key, value in fields.items():
            if (not isinstance(key, str) or not 1 <= len(key.encode("utf-8")) <= 128
                    or key != key.strip() or key.lower() in _RESERVED
                    or len(_scalar(value).encode("utf-8")) > 4096):
                raise ValueError("invalid searchable event field")
        occurred = _timestamp(event.get("occurred_at", ""))
        for field in ("baseline_alert_at", "candidate_alert_at"):
            alert = _timestamp(event.get(field, ""))
            if alert is not None and (occurred is None or alert < occurred):
                raise ValueError("alert time must follow occurred_at")
        content = _content_hash(event)
        if content in contents:
            raise ValueError("duplicate event content")
        ids.add(event_id)
        contents.add(content)
        events.append(event)
    if not events:
        raise ValueError("dataset has no events")
    return {"events": events, "ids": ids, "contents": contents,
            "provenance": {"sha256": _hash(raw.encode("utf-8")), "events": len(events),
                           "attacks": sum(e["label"] == "attack" for e in events),
                           "benign": sum(e["label"] == "benign" for e in events)}}


def _validate_rule(rule: dict) -> None:
    if (not isinstance(rule, dict) or set(rule) != {"name", "any"}
            or not isinstance(rule["name"], str) or not 1 <= len(rule["name"]) <= 120
            or not isinstance(rule["any"], list) or not 1 <= len(rule["any"]) <= 24):
        raise ValueError("invalid closed-loop rule")
    for branch in rule["any"]:
        if (not isinstance(branch, dict) or set(branch) != {"all"}
                or not isinstance(branch["all"], list) or not 1 <= len(branch["all"]) <= 12):
            raise ValueError("invalid closed-loop rule branch")
        for condition in branch["all"]:
            if (not isinstance(condition, dict)
                    or set(condition) - {"field", "op", "value", "case_sensitive"}
                    or not {"field", "op", "value"} <= set(condition)
                    or not isinstance(condition["field"], str)
                    or not 1 <= len(condition["field"].encode("utf-8")) <= 128
                    or condition["field"] != condition["field"].strip()
                    or condition["field"].lower() in _RESERVED
                    or condition["op"] not in ("equals", "contains")
                    or not isinstance(condition["value"], str)
                    or not 1 <= len(condition["value"].encode("utf-8")) <= 1024
                    or type(condition.get("case_sensitive", False)) is not bool):
                raise ValueError("invalid closed-loop rule condition")


def _match(event: dict, rule: dict) -> tuple[str, list[str]]:
    unknown, missing = False, set()
    for branch in rule["any"]:
        branch_unknown, branch_false = False, False
        for condition in branch["all"]:
            if condition["field"] not in event["fields"]:
                branch_unknown = True
                missing.add(condition["field"])
                continue
            actual = _scalar(event["fields"][condition["field"]])
            expected = condition["value"]
            if not condition.get("case_sensitive", False):
                actual, expected = actual.lower(), expected.lower()
            hit = actual == expected if condition["op"] == "equals" else expected in actual
            branch_false |= not hit
        if not branch_false and not branch_unknown:
            return "match", []
        if not branch_false and branch_unknown:
            unknown = True
    return ("unknown" if unknown else "no_match"), sorted(missing)


def _ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def _metrics(events: list[dict], rule: dict, kind: str, timestamps_confirmed: bool) -> dict:
    counts = {key: 0 for key in ("tp", "fp", "tn", "fn", "unknown_attack", "unknown_benign")}
    delays = []
    for event in events:
        state, _ = _match(event, rule)
        label = event["label"]
        key = ({("attack", "match"): "tp", ("attack", "no_match"): "fn",
                ("attack", "unknown"): "unknown_attack", ("benign", "match"): "fp",
                ("benign", "no_match"): "tn", ("benign", "unknown"): "unknown_benign"})[(label, state)]
        counts[key] += 1
        if timestamps_confirmed and label == "attack" and state == "match":
            occurred = _timestamp(event.get("occurred_at", ""))
            alert = _timestamp(event.get(f"{kind}_alert_at", ""))
            if occurred is not None and alert is not None:
                delays.append((alert - occurred).total_seconds())
    return {**counts,
            "precision": _ratio(counts["tp"], counts["tp"] + counts["fp"]),
            "recall": (_ratio(counts["tp"], counts["tp"] + counts["fn"])
                       if counts["unknown_attack"] == 0 else None),
            "false_positive_rate": (_ratio(counts["fp"], counts["fp"] + counts["tn"])
                                    if counts["unknown_benign"] == 0 else None),
            "accuracy": (_ratio(counts["tp"] + counts["tn"], len(events))
                         if not counts["unknown_attack"] + counts["unknown_benign"] else None),
            "mttd_seconds": (sum(delays) / counts["tp"] if timestamps_confirmed
                             and counts["tp"] > 0 and len(delays) == counts["tp"] else None),
            "timed_detections": len(delays)}


def evaluate(data: dict) -> dict:
    if (not isinstance(data, dict) or set(data) - {
            "scenario", "finding_id", "case_id", "baseline_rule", "candidate_rule",
            "tuning_logs", "evaluation_logs", "notes", "timestamp_provenance_confirmed"}
            or not isinstance(data.get("scenario"), str)
            or not 1 <= len(data["scenario"].strip()) <= 200
            or not isinstance(data.get("notes", ""), str) or len(data.get("notes", "")) > 4000
            or type(data.get("timestamp_provenance_confirmed", False)) is not bool):
        raise ValueError("invalid closed-loop scenario")
    for key in ("finding_id", "case_id"):
        if type(data.get(key, 0)) is not int or data.get(key, 0) < 0:
            raise ValueError("invalid closed-loop relation ID")
    baseline, candidate = data.get("baseline_rule"), data.get("candidate_rule")
    _validate_rule(baseline)
    _validate_rule(candidate)
    tuning_raw, evaluation_raw = data.get("tuning_logs"), data.get("evaluation_logs")
    if not isinstance(tuning_raw, str) or not isinstance(evaluation_raw, str):
        raise TypeError("closed-loop datasets must be JSONL text")
    if len(tuning_raw.encode("utf-8")) + len(evaluation_raw.encode("utf-8")) > 2 << 20:
        raise ValueError("closed-loop datasets exceed 2 MiB")
    tuning, evaluation = parse_dataset(tuning_raw), parse_dataset(evaluation_raw)
    if tuning["ids"] & evaluation["ids"] or tuning["contents"] & evaluation["contents"]:
        raise ValueError("tuning and held-out evaluation datasets overlap")
    confirmed = data.get("timestamp_provenance_confirmed", False)
    def comparison(events):
        return {"baseline": _metrics(events, baseline, "baseline", confirmed),
                "candidate": _metrics(events, candidate, "candidate", confirmed)}
    evidence, priorities = [], {key: [] for key in ("missing_fields", "missed_attack", "false_positive")}
    for event in evaluation["events"]:
        before, _ = _match(event, baseline)
        after, missing = _match(event, candidate)
        evidence.append({"event_id": event["event_id"], "label": event["label"],
                         "baseline": before, "candidate": after, "missing_fields": missing})
        if after == "unknown":
            priorities["missing_fields"].append(event["event_id"])
        elif event["label"] == "attack" and after == "no_match":
            priorities["missed_attack"].append(event["event_id"])
        elif event["label"] == "benign" and after == "match":
            priorities["false_positive"].append(event["event_id"])
    tuning_result, evaluation_result = comparison(tuning["events"]), comparison(evaluation["events"])
    warnings = ["offline_only", "labels_supplied_by_uploader",
                "held_out_status_declared_by_uploader", "candidate_requires_independent_live_validation"]
    if not evaluation["provenance"]["attacks"] or not evaluation["provenance"]["benign"]:
        warnings.append("evaluation_missing_attack_or_benign_class")
    if not confirmed:
        warnings.append("mttd_unverified")
    elif (evaluation_result["baseline"]["mttd_seconds"] is None
          or evaluation_result["candidate"]["mttd_seconds"] is None):
        warnings.append("mttd_incomplete_timestamps")
    return {"engine": ENGINE, "scope": "offline_labeled_rule_evaluation",
            "tuning": tuning["provenance"], "evaluation": evaluation["provenance"],
            "baseline_rule_sha256": _hash(json.dumps(baseline, sort_keys=True).encode()),
            "candidate_rule_sha256": _hash(json.dumps(candidate, sort_keys=True).encode()),
            "tuning_comparison": tuning_result, "evaluation_comparison": evaluation_result,
            "evidence": evidence,
            "next_validation_priorities": [{"kind": kind, "event_ids": ids}
                                           for kind, ids in priorities.items() if ids],
            "warnings": warnings}
