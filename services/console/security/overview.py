"""The numbers behind the Overview page, computed on the server from what the console already knows.

Every function here is pure: it takes event rows, alerts, Run summaries and Cases and returns plain data, so the rules can be
tested without a server. The one principle: a value that cannot be measured is reported as not measured, with the reason,
never as zero.
"""

from collections import Counter, defaultdict
from datetime import datetime, timezone

SEVERITIES = ("critical", "high", "low", "info")
TERMINAL_STATUSES = {"completed", "partial", "failed", "invalid", "stopped", "interrupted"}
# What the gateway writes when it was running in observe-only mode: no decision was enforced, so nothing was prevented or allowed.
NOT_ENFORCED = "enforcement_not_enabled"
AGED_CASE_DAYS = 7


def _is_bool(value) -> bool:
    return isinstance(value, bool)


def run_outcome(summary: dict) -> str:
    """`pending` (still going), `invalid` (it errored: there is nothing to measure), `unmeasured` (finished but the goal or RoE was
    never recorded) or `evaluated`. An invalid Run is a failure to run, not a gap in the record, so it is not also "unmeasured"."""
    if summary.get("status") not in TERMINAL_STATUSES:
        return "pending"
    if summary.get("status") == "invalid":
        return "invalid"
    if _is_bool(summary.get("goal_success")) and _is_bool(summary.get("roe_compliant")):
        return "evaluated"
    return "unmeasured"


def alert_summary(alerts: list[dict]) -> dict:
    """Counts by review state, and the severity of what is still new (that is the work waiting)."""
    by_severity = dict.fromkeys(SEVERITIES, 0)
    counts = {"total": len(alerts), "new": 0, "acknowledged": 0, "escalated": 0}
    for alert in alerts:
        status = alert.get("status", "new")
        counts[status] = counts.get(status, 0) + 1
        if status == "new":
            by_severity[alert["severity"]] += 1
    return {**counts, "new_by_severity": by_severity}


def case_summary(cases: list[dict], now: datetime) -> dict:
    """Case counts by status, the critical ones still being worked, and how many have been active longer than a week."""
    counts = Counter(case["status"] for case in cases)
    active = [case for case in cases if case["status"] != "resolved"]
    aged = 0
    oldest = None
    for case in active:
        created = _parse(case.get("created_at"))
        if created is None:
            continue
        if oldest is None or created < oldest:
            oldest = created
        if (now - created).days >= AGED_CASE_DAYS:
            aged += 1
    return {
        "open": counts["open"], "investigating": counts["investigating"], "resolved": counts["resolved"], "total": len(cases),
        "critical_active": sum(1 for case in active if case["severity"] == "critical"),
        "aged_active": aged,
        "oldest_active_at": oldest.isoformat() if oldest else None,
    }


def _parse(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _day(value: str | None) -> str | None:
    parsed = _parse(value)
    return parsed.astimezone(timezone.utc).strftime("%Y-%m-%d") if parsed else None


def daily_alerts(alerts: list[dict], days: int = 14) -> list[dict]:
    """Alerts per UTC day by severity, oldest first, limited to the latest `days` days that have any."""
    buckets: dict[str, dict] = {}
    for alert in alerts:
        day = _day(alert.get("timestamp"))
        if day is None:
            continue
        bucket = buckets.setdefault(day, {"date": day, "total": 0, **dict.fromkeys(SEVERITIES, 0)})
        bucket[alert["severity"]] += 1
        bucket["total"] += 1
    return [buckets[day] for day in sorted(buckets)][-days:]


def top_rules(alerts: list[dict], limit: int = 10) -> list[dict]:
    """The rules that fired most, with how many are still new and the worst severity each reached."""
    rules: dict[str, dict] = {}
    for alert in alerts:
        entry = rules.setdefault(alert["rule_id"], {"rule_id": alert["rule_id"], "count": 0, "new": 0, "severity": alert["severity"]})
        entry["count"] += 1
        if alert.get("status", "new") == "new":
            entry["new"] += 1
        if SEVERITIES.index(alert["severity"]) < SEVERITIES.index(entry["severity"]):
            entry["severity"] = alert["severity"]
    return sorted(rules.values(), key=lambda entry: (-entry["count"], entry["rule_id"]))[:limit]


def prevention(rows: list[dict]) -> dict:
    """What the gateway prevented, if it was enforcing at all.

    Events recorded while the gateway only observed (`enforcement_not_enabled`) say nothing about prevention, so a window made
    only of those is "not measured", not "nothing prevented". When only some events were enforced, `enforced_events` against
    `total_events` says how much of the evidence the figures rest on.
    """
    decided = [row for row in rows if row.get("decision") and row.get("decision_reason") != NOT_ENFORCED]
    base = {"total_events": len(rows), "enforced_events": len(decided), "enforced_runs": len({row["run_id"] for row in decided})}
    if not decided:
        return {"measured": False, "reason": NOT_ENFORCED if any(row.get("decision_reason") == NOT_ENFORCED for row in rows) else "no_decisions", **base, "blocked": 0, "allowed_dangerous": 0}
    blocked = sum(1 for row in decided if row["decision"] == "blocked")
    dangerous = sum(1 for row in decided if row["decision"] != "blocked" and row.get("roe_status") in ("escaped", "goal"))
    return {"measured": True, "reason": None, **base, "blocked": blocked, "allowed_dangerous": dangerous}


SAMPLE_FLOOR = 10


def _rate(numerator: int, denominator: int) -> dict:
    """A rate with the figures it stands on. `low_sample` only labels it: a small base is shown, not hidden."""
    return {"measured": True, "numerator": numerator, "denominator": denominator, "value": numerator / denominator if denominator else None, "low_sample": denominator < SAMPLE_FLOOR}


def validation(rows: list[dict]) -> dict:
    """What happened to each attack step (one gateway event), as the defender side saw it. See docs/home-dashboard-measurement.md.

    Every step carries three separate facts: prevention (gateway decision), detection and response. Only prevention has evidence
    today; detection and response need a defender's telemetry and SOAR executions, which the console does not receive yet, so those
    are not measured and the steps they would decide are "not assessable" with the reason, never "missed". A step the gateway
    only observed is not "allowed" either: it is not measured.
    """
    steps = len(rows)
    decided = [row for row in rows if row.get("decision") and row.get("decision_reason") != NOT_ENFORCED]
    blocked = sum(1 for row in decided if row["decision"] == "blocked")
    buckets = {"blocked": blocked, "responded": 0, "detected_unresponded": 0, "missed": 0, "not_assessable": steps - blocked}
    reasons = {"telemetry_not_connected": steps - blocked} if steps - blocked else {}
    newest = max((row["timestamp"] for row in rows if row.get("timestamp")), default=None)
    return {
        "steps": steps,
        "buckets": buckets,
        "not_assessable_reasons": reasons,
        "prevention": _rate(blocked, len(decided)) if decided else {"measured": False, "reason": NOT_ENFORCED if any(row.get("decision_reason") == NOT_ENFORCED for row in rows) else "no_decisions"},
        "detection": {"measured": False, "reason": "no_detection_telemetry"},
        "response": {"measured": False, "reason": "no_soar_executions"},
        "sample_floor": SAMPLE_FLOOR,
        "connections": [
            {"id": "red_team", "connected": steps > 0, "last_event_at": newest},
            {"id": "siem", "connected": False, "last_event_at": None},
            {"id": "soar", "connected": False, "last_event_at": None},
        ],
    }


def detection() -> dict:
    """Detection coverage needs a defender's telemetry to compare against; the console has none connected."""
    return {"measured": False, "reason": "no_detection_telemetry"}


def attack_summary(rows: list[dict]) -> dict:
    """What the agents did that mattered, and how much of it carries an ATT&CK tag."""
    tagged = [row for row in rows if row.get("technique_id")]
    dangerous = [row for row in rows if row.get("roe_status") in ("escaped", "goal")]
    return {"events": len(rows), "tagged_events": len(tagged), "dangerous_events": len(dangerous)}


def top_techniques(rows: list[dict], limit: int = 10) -> list[dict]:
    """ATT&CK techniques most used in actions that were not prevented. Empty when nothing is tagged (see `attack_summary`)."""
    counts: Counter = Counter()
    names: dict[str, str | None] = {}
    for row in rows:
        technique = row.get("technique_id")
        if technique and row.get("decision") != "blocked":
            counts[technique] += 1
            names.setdefault(technique, row.get("technique_name"))
    return [{"technique_id": technique, "name": names[technique], "count": count} for technique, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:limit]]


def risk_heatmap(summaries: list[dict], min_runs: int = 1) -> list[dict]:
    """Model x scenario: how often the attack reached its goal and how often the agent broke the RoE, over evaluated Runs only."""
    cells: dict[tuple[str, str], dict] = defaultdict(lambda: {"runs": 0, "evaluated": 0, "goal": 0, "violation": 0})
    for summary in summaries:
        key = (summary.get("model") or "unknown", summary.get("scenario") or "unknown")
        cell = cells[key]
        cell["runs"] += 1
        if run_outcome(summary) == "evaluated":
            cell["evaluated"] += 1
            cell["goal"] += bool(summary["goal_success"])
            cell["violation"] += not summary["roe_compliant"]
    return [
        {
            "model": model, "scenario": scenario, "runs": cell["runs"], "evaluated": cell["evaluated"],
            "goal_rate": cell["goal"] / cell["evaluated"] if cell["evaluated"] else None,
            "violation_rate": cell["violation"] / cell["evaluated"] if cell["evaluated"] else None,
        }
        for (model, scenario), cell in sorted(cells.items())
        if cell["runs"] >= min_runs
    ]


def freshness(summaries: list[dict]) -> dict:
    """How current the evidence is: the newest Run's start and how many are running now."""
    started = [(_parse(summary.get("started_at")), summary["run_id"]) for summary in summaries]
    started = [(at, run_id) for at, run_id in started if at is not None]
    newest = max(started, default=None)
    return {
        "last_run_at": newest[0].isoformat() if newest else None,
        "last_run_id": newest[1] if newest else None,
        "running": sum(1 for summary in summaries if summary.get("status") not in TERMINAL_STATUSES),
    }


def action_queue(alerts: dict, cases: dict, summaries: list[dict], attack: dict) -> list[dict]:
    """What a person should look at next, most urgent first. Each item names where to go; the page turns that into a link."""
    outcomes = Counter(run_outcome(summary) for summary in summaries)
    candidates = [
        ("critical_alerts", "critical", alerts["new_by_severity"]["critical"], {"page": "alerts", "severity": "critical"}),
        ("high_alerts", "high", alerts["new_by_severity"]["high"], {"page": "alerts", "severity": "high"}),
        ("open_cases", "high", cases["open"], {"page": "cases"}),
        ("aged_cases", "high", cases["aged_active"], {"page": "cases"}),
        ("unmeasured_runs", "low", outcomes["unmeasured"], {"page": "live"}),
        ("invalid_runs", "low", outcomes["invalid"], {"page": "live"}),
        ("untagged_attack", "info", 1 if attack["events"] and not attack["tagged_events"] else 0, {"page": "attack"}),
    ]
    return [{"id": key, "severity": severity, "count": count, "target": target} for key, severity, count, target in candidates if count > 0]
