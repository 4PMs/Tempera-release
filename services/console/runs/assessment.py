"""Normalize Tempera-owned red-team assessment facts attached to an event.

This is deliberately not an external SIEM/SOAR adapter. The runner may write
the assessment facts after exercising the detection, Case and response stages.
Missing facts stay unmeasured instead of becoming false failures.
"""

GATEWAY_STATUSES = {"blocked", "allowed", "unmeasured"}
DETECTION_STATUSES = {"detected", "missed", "unmeasured"}
CASE_STATUSES = {"created", "not_created", "unmeasured"}
RESPONSE_STATUSES = {"executed", "failed", "pending_approval", "none", "unmeasured"}


def _status(value, allowed: set[str], default: str = "unmeasured") -> str:
    return value if isinstance(value, str) and value in allowed else default


def event_assessment(row: dict) -> dict:
    """Return independent stage facts for one red-team event."""
    gateway = "unmeasured"
    if row.get("decision_reason") != "enforcement_not_enabled":
        if row.get("decision") in {"blocked", "allowed"}:
            gateway = row["decision"]

    supplied = row.get("assessment") if isinstance(row.get("assessment"), dict) else {}
    return {
        "gateway": gateway,
        "detection": _status(supplied.get("detection"), DETECTION_STATUSES),
        "case": _status(supplied.get("case"), CASE_STATUSES),
        "response": _status(supplied.get("response"), RESPONSE_STATUSES),
    }


def assessment_summary(rows: list[dict], alerts: list[dict] | None = None) -> dict:
    """Summarize independent assessment stages without turning missing facts into failures."""
    alert_by_event = {(item.get("run_id"), item.get("seq")): item for item in alerts or []}
    stages = {
        "gateway": {status: 0 for status in GATEWAY_STATUSES},
        "detection": {status: 0 for status in DETECTION_STATUSES},
        "case": {status: 0 for status in CASE_STATUSES},
        "response": {status: 0 for status in RESPONSE_STATUSES},
    }
    for row in rows:
        facts = event_assessment(row)
        alert = alert_by_event.get((row.get("run_id"), row.get("seq")))
        if facts["detection"] == "unmeasured" and alert:
            facts["detection"] = "detected"
        if facts["case"] == "unmeasured" and alert:
            facts["case"] = "created" if alert.get("case_id") else "not_created"
        for stage, status in facts.items():
            stages[stage][status] += 1
    return {"total_events": len(rows), "stages": stages}
