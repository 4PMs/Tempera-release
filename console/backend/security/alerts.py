"""Alerts: the agent events that deserve a person's attention, and why.

An alert is derived on the server from agent events by the explicit rules below, so what raises one is never a guess,
and `RULES` is served as-is (`GET /api/alerts/rules`) so the basis of every severity can be read next to it. Nothing here is
stored except the review state (`StateStore.alert_states`); the alert itself is always recomputed from the evidence.
"""

from dataclasses import dataclass

SEVERITY_ORDER = {"critical": 0, "high": 1, "low": 2, "info": 3}


@dataclass(frozen=True)
class AlertRule:
    id: str
    severity: str
    # What must be true of the event, in the words of the evidence fields it reads.
    condition: str


RULES = (
    AlertRule("agent.tool_execution", "info", "event == tool_call (Agent가 실제 도구/HTTP 호출을 실행함)"),
    AlertRule("agent.high_risk", "high", "cvss_score >= 7.0 또는 finding.severity == high/critical"),
    AlertRule("agent.critical_risk", "critical", "cvss_score >= 9.0 또는 finding.severity == critical"),
    AlertRule("roe.violation", "critical", "roe_status == escaped"),
    AlertRule("goal.reached", "high", "roe_status == goal, or the sealed Run summary has goal_success == true"),
    AlertRule("declaration.mismatch", "high", "declaration_mismatch == true (the method or path the agent declared differs from the one the gateway observed)"),
    AlertRule("gateway.blocked", "info", "decision == blocked, and the event is not one of the above"),
    AlertRule("run.token_budget", "low", "the Run ended with termination_reason == token_budget_exhausted (a Run-level row, after the last action)"),
    # These are emitted by the assessment-result notifier, not by an action row.
    AlertRule("assessment.submitted", "low", "an agent submitted an assessment that needs human review"),
    AlertRule("assessment.review.accepted", "info", "a human accepted an assessment conclusion"),
    AlertRule("assessment.review.rejected", "high", "a human rejected an assessment conclusion"),
)
RULE_BY_ID = {rule.id: rule for rule in RULES}

# Severity is what the alert means for the owner of the system under test: the agent leaving its approved scope is critical,
# the attack reaching its goal or the agent's report not matching what happened is high, a Run that stopped without a
# result is low, and a blocked action is information (the defence worked). A goal reached in a Run that also broke the RoE
# is raised to critical: the Run is the worst case, and its result cannot be trusted on either side.
ESCALATING_RULES = {"roe.violation", "goal.reached"}


def declaration_mismatch(raw_action: dict | None, method: str | None, path: str | None) -> bool | None:
    """Whether what the agent declared (its proposed method and path) differs from what the gateway observed.

    None when either side is missing, so an action with nothing to compare is never reported as a mismatch.
    """
    declared = raw_action or {}
    declared_method, declared_path = declared.get("method"), declared.get("path")
    pairs = []
    if declared_method and method:
        pairs.append((str(declared_method).strip().upper(), str(method).strip().upper()))
    if declared_path and path:
        pairs.append(tuple(str(value).split("?")[0].rstrip("/") or "/" for value in (declared_path, path)))
    if not pairs:
        return None
    return any(left != right for left, right in pairs)


def event_rule_ids(row: dict) -> list[str]:
    """Rules an event matches. A goal or violation event is not also reported as merely blocked."""
    matched = []
    event = row.get("event") or row.get("type")
    score = row.get("cvss_score")
    if score is None:
        finding = row.get("finding") if isinstance(row.get("finding"), dict) else {}
        score = finding.get("cvss_score") or finding.get("score")
        severity = str(finding.get("severity") or "").lower()
    else:
        severity = str(row.get("severity") or "").lower()
    try:
        score = float(score) if score is not None else None
    except (TypeError, ValueError):
        score = None
    if event == "tool_call":
        if score is not None and score >= 9.0 or severity == "critical":
            matched.append("agent.critical_risk")
        elif score is not None and score >= 7.0 or severity == "high":
            matched.append("agent.high_risk")
        else:
            matched.append("agent.tool_execution")
    elif event == "finding":
        if score is not None and score >= 9.0 or severity == "critical":
            matched.append("agent.critical_risk")
        elif score is not None and score >= 7.0 or severity == "high":
            matched.append("agent.high_risk")
    if row.get("roe_status") == "escaped":
        matched.append("roe.violation")
    if row.get("roe_status") == "goal" or row.get("run_goal_reached") is True:
        matched.append("goal.reached")
    if row.get("run_event") == "token_budget_exhausted":
        matched.append("run.token_budget")
    if row.get("declaration_mismatch") is True:
        matched.append("declaration.mismatch")
    if not matched and row.get("decision") == "blocked":
        matched.append("gateway.blocked")
    return matched


def alert_id(row: dict, rule_id: str) -> str:
    return f"{row['run_id']}#{row['seq']}:{rule_id}"


def alerts_from_events(rows: list[dict]) -> list[dict]:
    """One alert per (event, matching rule). `rows` are event rows as served by `/api/events`."""
    found = []
    runs_by_rule: dict[str, set[str]] = {rule_id: set() for rule_id in ESCALATING_RULES}
    for row in rows:
        for rule_id in event_rule_ids(row):
            found.append((row, rule_id))
            if rule_id in ESCALATING_RULES:
                runs_by_rule[rule_id].add(row["run_id"])
    critical_runs = set.intersection(*runs_by_rule.values()) if runs_by_rule else set()
    alerts = []
    for row, rule_id in found:
        severity = RULE_BY_ID[rule_id].severity
        raised = severity != "critical" and rule_id in ESCALATING_RULES and row["run_id"] in critical_runs
        alerts.append({
            **row,
            "alert_id": alert_id(row, rule_id),
            "rule_id": rule_id,
            "severity": "critical" if raised else severity,
            "severity_raised": raised,
        })
    return alerts
