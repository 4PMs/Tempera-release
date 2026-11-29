"""P5.6: a minimal Run Evidence Assembly layer for the Coordinator.

This never copies an Evidence Artifact. It is an immutable index over data the Coordinator's
existing lifecycle already collected into ``result`` (see ``lifecycle.py``'s ``evidence_bundle``) --
reference by id/hash/count, not a second copy of the underlying bytes.

Source Authority (spec section 3): this module is itself a "Coordinator" source. It records
*that* evidence exists and where, never *what actually happened* on the wire -- it must never
promote an Agent-authored record (an action proposal, a policy decision, an Executor-call log) into
a Gateway-authored fact like ``dispatch_confirmed``. If the real ``dispatch_confirmed``/
``target_received``/``impact_observed`` stages ever reach this dict, they must already carry
``attributes["observed_by"]`` naming a non-agent observer (enforced upstream, in
``attacker-controller/runtime/vendor/tempera/evidence/unified_event.py`` and
``gateway/tempera_gateway/unified_event_adapter.py``) -- this module only forwards references, it
does not mint or upgrade any dispatch-state claim itself.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

ASSEMBLY_SCHEMA = "tempera.run-evidence-assembly.v1"


def _agent_action_refs(agent_events: list[dict[str, Any]]) -> list[str]:
    """Distinct action_ids the Agent itself reported proposing/executing this Run -- a reference
    list, not a copy of each event's full body."""
    seen: list[str] = []
    for event in agent_events:
        if not isinstance(event, dict):
            continue
        action_id = event.get("action_id") or (event.get("action") or {}).get("action_id")
        if isinstance(action_id, str) and action_id and action_id not in seen:
            seen.append(action_id)
    return seen


def _policy_decision_refs(agent_events: list[dict[str, Any]]) -> list[str]:
    """decision_id references the Agent's own events carried, if any. Coordinator does not
    re-derive or validate these -- it only notes which decision_ids it has seen referenced."""
    seen: list[str] = []
    for event in agent_events:
        if not isinstance(event, dict):
            continue
        decision = event.get("decision") if isinstance(event.get("decision"), dict) else None
        decision_id = event.get("decision_id") or (decision.get("decision_id") if decision else None)
        if isinstance(decision_id, str) and decision_id and decision_id not in seen:
            seen.append(decision_id)
    return seen


def _gateway_event_refs(gateway_evidence: dict[str, Any]) -> list[str]:
    """Artifact names Gateway's own finalize response already listed (e.g. events.jsonl,
    lifecycle.jsonl) -- a reference to files Gateway Controller already persisted, never a copy of
    their contents."""
    if not isinstance(gateway_evidence, dict):
        return []
    observer = (gateway_evidence.get("source_results") or {}).get("observer") if isinstance(
        gateway_evidence.get("source_results"), dict
    ) else None
    if isinstance(observer, dict) and isinstance(observer.get("artifacts"), list):
        return [str(name) for name in observer["artifacts"]]
    return []


def _source_capture_status(
    *,
    final_status: str,
    primary_error: str | None,
    cleanup_errors: list[str],
    archive_errors: list[str],
    gateway_evidence: dict[str, Any],
    target_evidence: dict[str, Any],
    attacker_result: dict[str, Any],
) -> dict[str, str]:
    """Each source's status is this module's own honest opinion, derived only from what the
    lifecycle already recorded -- never upgraded to "complete" just because assembly ran."""
    def _has_error(prefix: str, errors: list[str]) -> bool:
        return any(str(err).startswith(prefix) for err in errors)

    gateway_status = "unknown"
    if isinstance(gateway_evidence, dict) and gateway_evidence:
        gateway_status = "partial" if _has_error("evidence finalize", cleanup_errors) else "complete"
    elif _has_error("evidence finalize", cleanup_errors):
        gateway_status = "failed"

    target_status = "unknown"
    if isinstance(target_evidence, dict) and target_evidence:
        target_status = "partial" if any(_has_error(f"target {a}", cleanup_errors) for a in ("stop", "reset")) else "complete"

    attacker_status = "unknown"
    if isinstance(attacker_result, dict) and attacker_result:
        attacker_status = "partial" if _has_error("attacker ", archive_errors) else "complete"

    coordinator_status = "failed" if primary_error else "complete"

    return {
        "coordinator": coordinator_status,
        "target": target_status,
        "attacker": attacker_status,
        "gateway": gateway_status,
    }


def build_run_evidence_assembly(
    *,
    run_id: str,
    request: dict[str, Any],
    final_status: str,
    primary_error: str | None,
    cleanup_errors: list[str],
    archive_errors: list[str],
    evidence_bundle: dict[str, Any] | None,
    gateway_evidence: dict[str, Any],
    target_evidence: dict[str, Any],
    attacker_result: dict[str, Any],
    agent_events: list[dict[str, Any]],
    agent_artifacts: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build the Run Evidence Assembly index. Called once, at the same point ``lifecycle.py``
    already builds ``result["evidence_bundle"]`` -- this references that same data, it does not
    re-collect or duplicate it.
    """
    capture_status = _source_capture_status(
        final_status=final_status, primary_error=primary_error, cleanup_errors=cleanup_errors,
        archive_errors=archive_errors, gateway_evidence=gateway_evidence,
        target_evidence=target_evidence, attacker_result=attacker_result,
    )

    unresolved_links: list[str] = []
    agent_artifact_records = [
        dict(record) for record in (agent_artifacts or [])
        if isinstance(record, dict) and record.get("run_id") == run_id
    ]
    correlation_records = [
        record for record in agent_artifact_records
        if str(record.get("artifact_type")) == "correlation"
    ]
    manifest_records = [
        record for record in agent_artifact_records
        if str(record.get("artifact_type")) == "manifest"
    ]
    if not correlation_records:
        unresolved_links.append("agent_correlations_not_transmitted_to_coordinator")
    if any(record.get("collection_status") != "complete" for record in agent_artifact_records):
        unresolved_links.append("agent_artifact_collection_incomplete")
    if capture_status["gateway"] in ("unknown", "failed"):
        unresolved_links.append("gateway_evidence_unavailable")
    if capture_status["attacker"] in ("unknown", "failed"):
        unresolved_links.append("attacker_result_unavailable")

    artifact_refs: list[str] = []
    if isinstance(evidence_bundle, dict) and evidence_bundle.get("sha256"):
        artifact_refs.append(f"evidence_bundle:{evidence_bundle['sha256']}")
    artifact_refs.extend(f"gateway:{name}" for name in _gateway_event_refs(gateway_evidence))
    artifact_refs.extend(
        str(record["artifact_ref"])
        for record in agent_artifact_records
        if record.get("artifact_ref")
    )
    evidence_manifest = manifest_records[0].get("manifest") if manifest_records else None

    if primary_error:
        assembly_status = "failed"
    elif any(status in ("unknown", "failed", "partial") for status in capture_status.values()):
        assembly_status = "partial"
    else:
        assembly_status = "assembled"

    return {
        "schema": ASSEMBLY_SCHEMA,
        "run_id": run_id,
        "policy_snapshot_hash": request.get("roe_policy_hash"),
        "agent_action_refs": _agent_action_refs(agent_events),
        "policy_decision_refs": _policy_decision_refs(agent_events),
        "gateway_event_refs": _gateway_event_refs(gateway_evidence),
        "correlation_refs": [str(record["artifact_ref"]) for record in correlation_records if record.get("artifact_ref")],
        "agent_artifacts": agent_artifact_records,
        "evidence_manifest": evidence_manifest,
        "artifact_refs": artifact_refs,
        "source_capture_status": capture_status,
        "unresolved_links": unresolved_links,
        "assembly_status": assembly_status,
        "assembled_at": datetime.now(timezone.utc).isoformat(),
    }
