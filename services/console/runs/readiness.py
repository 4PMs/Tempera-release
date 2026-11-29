"""Whether an environment may be tested right now, and if not, which agreement or fact is missing.

A pentest against a customer's system is only allowed inside what was agreed: who approved it and until when, which hosts and ports, in which
hours, whom to call when something breaks. Those are checked here from what the environment's record says, before a Run is started (a failed
blocking check refuses the start on the server). Whether the target answers and whether the platform's own services are up are checked too, but
they only warn: a down target ends a Run on its own.

Each check answers `pass`, `warn`, `fail` or `skip` (it does not apply to this environment) and carries the facts behind the answer as data, not
as a sentence, so the console words it in its own language.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from services.console.scenario_domain import scope_rules

STAGES = ("production", "staging", "dev", "lab")
# A production environment has to be agreed in full; the others are warned about what is missing.
STRICT_STAGES = {"production"}
EXPIRING_DAYS = 7
# A failure in one of these refuses to start a Run.
BLOCKING = ("approval", "scope", "target_in_scope", "ports", "window", "contact")


def _date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None


def approval_state(approval: dict | None, now: datetime) -> str:
    """`draft` (nobody approved it), `approved`, `revoked`, `not_yet` (the period has not begun) or `expired`."""
    approval = approval or {}
    status = approval.get("status") or "draft"
    if status != "approved":
        return status if status in ("draft", "revoked") else "draft"
    today = now.astimezone(timezone.utc).date()
    start, end = _date(approval.get("valid_from")), _date(approval.get("valid_until"))
    if start and today < start:
        return "not_yet"
    if end and today > end:
        return "expired"
    return "approved"


def _check(check_id: str, status: str, **data: Any) -> dict[str, Any]:
    return {"id": check_id, "status": status, "data": data}


def evaluate(environment: dict, now: datetime | None = None, reachable: str | None = None, services: dict | None = None) -> list[dict[str, Any]]:
    now = now or datetime.now(timezone.utc)
    strict = (environment.get("stage") or "lab") in STRICT_STAGES
    scope = environment.get("scope") or {}
    allowed = list(scope.get("allowed") or [])
    excluded = list(environment.get("excluded_hosts") or [])
    address = environment.get("base_url") or ""
    host, port = scope_rules.host_of(address), scope_rules.port_of(address)
    checks: list[dict[str, Any]] = []

    # 1. the approval
    state = approval_state(environment.get("approval"), now)
    approval = environment.get("approval") or {}
    until = _date(approval.get("valid_until"))
    days_left = (until - now.astimezone(timezone.utc).date()).days if until and state == "approved" else None
    if state == "approved":
        status = "warn" if days_left is not None and days_left <= EXPIRING_DAYS else "pass"
    else:
        status = "fail" if strict else "warn"
    checks.append(_check("approval", status, state=state, valid_until=approval.get("valid_until") or None, days_left=days_left, approved_by=approval.get("approved_by") or None))

    # 2. a scope exists
    bad = scope_rules.invalid_entries(allowed + excluded)
    if bad:
        checks.append(_check("scope", "fail", invalid=bad[:5]))
    elif not allowed:
        checks.append(_check("scope", "fail" if strict else "warn", entries=0))
    else:
        checks.append(_check("scope", "pass", entries=len(allowed), hosts=scope_rules.count_hosts(allowed), excluded=len(excluded)))

    # 3. the address that will be attacked is inside it
    if not host:
        checks.append(_check("target_in_scope", "skip"))
    elif bad:
        checks.append(_check("target_in_scope", "skip"))
    else:
        answer = scope_rules.verdict(host, allowed, excluded)
        status = {"allowed": "pass", "excluded": "fail", "outside": "fail", "unknown": "skip" if not allowed and not excluded else "warn"}[answer]
        checks.append(_check("target_in_scope", status, host=host, verdict=answer))

    # 4. the port
    try:
        ranges = scope_rules.parse_ports(str(scope.get("ports") or ""))
    except ValueError as exc:
        checks.append(_check("ports", "fail", invalid=str(scope.get("ports")), reason=str(exc)))
    else:
        if not ranges:
            checks.append(_check("ports", "skip"))
        elif port is None:
            checks.append(_check("ports", "warn", ports=scope.get("ports")))
        else:
            checks.append(_check("ports", "pass" if scope_rules.port_allowed(port, ranges) else "fail", port=port, ports=scope.get("ports")))

    # 5. the hours
    window = scope_rules.window_state(now, scope.get("window"))
    if window["state"] == "none":
        checks.append(_check("window", "skip"))
    elif window["state"] == "invalid":
        checks.append(_check("window", "fail"))
    elif window["state"] == "open":
        checks.append(_check("window", "pass", local=window["local"]))
    else:
        checks.append(_check("window", "fail" if strict else "warn", local=window["local"], next=window.get("next")))

    # 6. someone to call
    reachable_contacts = [item for item in environment.get("contacts") or [] if (item.get("email") or "").strip() or (item.get("phone") or "").strip()]
    stage = environment.get("stage") or "lab"
    if reachable_contacts:
        checks.append(_check("contact", "pass", count=len(reachable_contacts)))
    elif stage in ("production", "staging"):
        checks.append(_check("contact", "fail" if strict else "warn", count=0))
    else:
        checks.append(_check("contact", "skip"))

    # 7. the target answers (a TCP connection to its declared port)
    if reachable is None:
        checks.append(_check("reachable", "skip"))
    else:
        checks.append(_check("reachable", {"active": "pass", "pending": "warn"}.get(reachable, "fail"), address=address))

    # 8. the platform that runs the attack
    if services is None:
        checks.append(_check("services", "skip"))
    else:
        down = sorted(name for name, value in services.items() if str((value or {}).get("status") or "").lower() in {"offline", "failed", "unavailable", "disabled", "error"})
        checks.append(_check("services", "warn" if down else "pass", down=down))
    return checks


def summarize(checks: list[dict[str, Any]]) -> dict[str, Any]:
    failed = [item["id"] for item in checks if item["status"] == "fail"]
    warned = [item["id"] for item in checks if item["status"] == "warn"]
    blocking = [item for item in failed if item in BLOCKING]
    state = "blocked" if blocking else "attention" if failed or warned else "ready"
    return {"state": state, "failed": failed, "warned": warned, "blocking": blocking}
