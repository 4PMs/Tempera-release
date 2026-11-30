import secrets
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from console.contracts.models import (AlertStateChange, AlertVerdictChange, CaseAlerts, CaseCreate,
                                     CaseTransition, CaseUpdate)
from ..security.alerts import SEVERITY_ORDER

class AlertAssignment(BaseModel):
    alert_id: str = Field(min_length=1, max_length=256)
    assignee: str | None = Field(max_length=120)


def create_router(store, alerts_by_ids):
    router = APIRouter()

    def _known_alerts_or_404(alert_ids: list[str]) -> list[dict]:
        found = alerts_by_ids(alert_ids)
        missing = sorted(set(alert_ids) - {item["alert_id"] for item in found})
        if missing:
            raise HTTPException(404, f"no such alert: {missing[0]}")
        return found

    def _case_or_404(case_id: str) -> dict:
        case = store.get_case(case_id)
        if case is None:
            raise HTTPException(404, "case not found")
        return case

    def _worst_severity(found: list[dict]) -> str:
        return min((item["severity"] for item in found), key=list(SEVERITY_ORDER).index)

    def _case_detail(case: dict) -> dict:
        """A Case with the alerts behind it, as they stand now."""
        return {**case, "alerts": sorted(alerts_by_ids(case["alert_ids"]), key=lambda item: (SEVERITY_ORDER[item["severity"]], item["timestamp"] or ""))}

    @router.post("/api/cases", status_code=201)
    def create_case(body: CaseCreate):
        """Escalate alerts into a new Case. The alerts become `escalated` and are then governed by the Case."""
        found = _known_alerts_or_404(body.alert_ids)
        try:
            case = store.create_case(
                f"case-{secrets.token_hex(6)}",
                body.title.strip(),
                body.description,
                _worst_severity(found),
                body.alert_ids,
                "local-console",
            )
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return _case_detail(case)

    @router.post("/api/cases/{case_id}/alerts")
    def add_alerts_to_case(case_id: str, body: CaseAlerts):
        _case_or_404(case_id)
        found = _known_alerts_or_404(body.alert_ids)
        try:
            case = store.add_case_alerts(
                case_id, body.alert_ids, _worst_severity(found), "local-console", body.move
            )
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return _case_detail(case)

    @router.post("/api/cases/{case_id}/alerts/remove")
    def remove_alerts_from_case(case_id: str, body: CaseAlerts):
        """Take alerts out of a Case; each returns to the review state it had before. (A POST, because alert ids carry characters a path cannot.)"""
        _case_or_404(case_id)
        try:
            case = store.remove_case_alerts(case_id, body.alert_ids, "local-console")
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return _case_detail(case)

    @router.patch("/api/cases/{case_id}")
    def update_case(case_id: str, body: CaseUpdate):
        _case_or_404(case_id)
        changes = body.model_dump(exclude_unset=True)
        if not changes:
            raise HTTPException(422, "nothing to change")
        title = changes["title"].strip() if changes.get("title") else None
        if "title" in changes and not title:
            raise HTTPException(422, "title must not be empty")
        description = (changes.get("description") or "").strip() or None
        case = store.update_case(
            case_id,
            title,
            description if "description" in changes else None,
            "local-console",
            clear_description="description" in changes and description is None,
        )
        return _case_detail(case)

    @router.post("/api/cases/{case_id}/transition")
    def transition_case(case_id: str, body: CaseTransition):
        _case_or_404(case_id)
        try:
            case = store.transition_case(case_id, body.action, body.note, "local-console")
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return _case_detail(case)

    @router.post("/api/alerts/state")
    def set_alert_state(body: AlertStateChange):
        """Acknowledge alerts, or reopen acknowledged ones. Each change is kept in the alert's history."""
        changed = store.set_alert_status(
            body.alert_ids, body.action, body.note, "local-console"
        )
        return {"changed": changed, "requested": len(set(body.alert_ids))}

    @router.post("/api/alerts/verdict")
    def set_alert_verdict(body: AlertVerdictChange):
        """Mark alerts as real findings or as noise, or clear the call. Kept in each alert's history; the review status is not touched."""
        changed = store.set_alert_verdict(
            body.alert_ids, body.verdict, body.note, "local-console"
        )
        return {"changed": changed, "requested": len(set(body.alert_ids))}

    @router.post("/api/alerts/assignee")
    def assign_alert(body: AlertAssignment):
        return {"changed": store.set_alert_assignee(body.alert_id, body.assignee, "local-console")}

    return router
