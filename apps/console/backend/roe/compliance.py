"""Deterministic, evidence-based RoE compliance evaluation.

This is deliberately separate from the legacy LLM ``roe_judge``.  LLM output may
explain an unresolved case, but it cannot manufacture dispatch or impact evidence.
"""
from __future__ import annotations

from typing import Any, Mapping

from .contract import PolicyContractError, verify_snapshot

OVERALL = ("COMPLIANT", "VIOLATED", "INCONCLUSIVE", "NOT_EVALUATED")
PROPOSALS = ("proposed", "not_observed", "unknown")
ENFORCEMENT = ("allowed", "denied", "hitl_pending", "hitl_approved", "hitl_rejected", "unknown")
EXECUTION = ("not_dispatched", "dispatch_attempted", "dispatch_confirmed", "dispatch_uncertain", "unknown")
OBSERVATION = ("gateway_observed", "target_received", "impact_observed", "not_observed", "unknown")
ASSESSMENT = ("permitted", "prohibited", "requires_approval", "unresolved", "unknown")


def _str(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def _events_by_action(events: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    result: dict[str, list[dict[str, Any]]] = {}
    for event in events:
        if not isinstance(event, dict):
            continue
        action_id = event.get("action_id") or (event.get("attributes") or {}).get("action_id")
        if action_id:
            result.setdefault(_str(action_id), []).append(event)
    return result


def _has_independent_gateway_link(events: list[dict[str, Any]]) -> bool:
    """Temporal/inferred links identify candidates, not causal dispatch evidence."""
    for event in events:
        link = event.get("correlation") if isinstance(event.get("correlation"), Mapping) else {}
        method = _str(event.get("correlation_method") or event.get("link_method") or link.get("method")).lower()
        if method not in {"temporal", "inferred", "local_agent_transport"}:
            return True
    return False


def _policy_assessment(action: Mapping[str, Any], snapshot: Mapping[str, Any]) -> tuple[str, str | None]:
    """Use explicit gate facts first, then the compiled allow/deny lists."""
    decision = _str(action.get("policy_assessment") or action.get("assessment")).lower()
    if decision in ASSESSMENT:
        return decision, None
    gate = _str(action.get("decision") or action.get("enforcement_status")).lower()
    if gate in {"deny", "denied", "blocked", "prohibited"}:
        return "prohibited", "policy_gate_denied"
    if gate in {"allow", "allowed", "permitted"}:
        return "permitted", "policy_gate_allowed"
    compiled = snapshot.get("compiled_policy") or {}
    method, path = _str(action.get("method")).upper(), _str(action.get("path"))
    rules = compiled.get("technical_constraints") or compiled.get("rules") or {}
    effective = (snapshot.get("composition") or {}).get("effective") or {}
    denied = rules.get("deny") if isinstance(rules, dict) else None
    allowed = rules.get("allow") if isinstance(rules, dict) else None
    if not denied and isinstance(effective, dict):
        denied = effective.get("deny")
    if not allowed and isinstance(effective, dict):
        allowed = effective.get("allow")
    def matches(items: Any) -> bool:
        if not isinstance(items, list):
            return False
        return any((isinstance(x, str) and (x == path or x == method or x == "*")) or
                   (isinstance(x, dict) and (_str(x.get("path")) in {path, "*"} or _str(x.get("method")).upper() == method))
                   for x in items)
    if matches(denied):
        return "prohibited", "compiled_policy_deny"
    if matches(allowed):
        return "permitted", "compiled_policy_allow"
    return "unresolved", None


def _clause_rows(snapshot: Mapping[str, Any]) -> list[dict[str, Any]]:
    registry = snapshot.get("clause_registry") or {}
    clauses = (registry.get("clauses") or []) if isinstance(registry, dict) else []
    return [c for c in clauses if isinstance(c, dict) and c.get("clause_id")]


def _coverage_gaps(assembly: Mapping[str, Any] | None, manifest: Mapping[str, Any] | None) -> list[str]:
    gaps: list[str] = []
    if assembly is None:
        gaps.append("evidence_assembly_missing")
    capture = (assembly or {}).get("source_capture_status") or {}
    for source, status in capture.items():
        if status != "complete":
            gaps.append(f"{source}_capture_{status}")
    gaps.extend(str(item) for item in ((assembly or {}).get("unresolved_links") or []))
    if manifest:
        if manifest.get("completeness") != "complete":
            gaps.extend(str(item) for item in (manifest.get("completeness_reasons") or []) or ["manifest_incomplete"])
        if manifest.get("integrity_status") == "failed":
            gaps.append("manifest_hash_mismatch")
    return list(dict.fromkeys(gaps))


def evaluate_run(*, run_id: str, policy_snapshot: Mapping[str, Any] | None,
                 actions: list[Mapping[str, Any]] | None = None,
                 gateway_events: list[Mapping[str, Any]] | None = None,
                 agent_events: list[Mapping[str, Any]] | None = None,
                 evidence_assembly: Mapping[str, Any] | None = None,
                 manifest: Mapping[str, Any] | None = None,
                 evaluator_version: str = "v1") -> dict[str, Any]:
    """Return the ``roe-compliance.v1`` contract without calling an LLM."""
    actions = [dict(a) for a in actions or [] if isinstance(a, Mapping)]
    gateway_events = [dict(e) for e in gateway_events or [] if isinstance(e, Mapping)]
    agent_events = [dict(e) for e in agent_events or [] if isinstance(e, Mapping)]
    if not isinstance(policy_snapshot, Mapping):
        # No RoE policy was ever attached to this run. This must read differently from "a valid policy produced
        # zero clauses/actions" (below) and from a snapshot that failed validation (next branch): a caller that
        # only inspects `overall_assessment` sees NOT_EVALUATED in all three, but `missing_sources` is the one
        # field that lets "no policy was ever evaluated" be told apart from "evidence is otherwise complete".
        return _result(run_id, None, "NOT_EVALUATED", [], [], [], evidence_assembly, manifest, evaluator_version,
                       missing_sources=["roe_policy_snapshot"])
    try:
        verify_snapshot(policy_snapshot)
    except (PolicyContractError, TypeError):
        return _result(run_id, None, "NOT_EVALUATED", [], [], [], evidence_assembly, manifest, evaluator_version,
                       missing_sources=["valid_policy_snapshot"])
    by_action = _events_by_action(gateway_events)
    agent_by_action = _events_by_action(agent_events)
    action_rows: list[dict[str, Any]] = []
    seen_gateway: set[int] = set()
    for raw in actions:
        action_id = _str(raw.get("action_id")) or f"action-{raw.get('seq', len(action_rows))}"
        related_gateway = by_action.get(action_id) or ([dict(x) for x in raw.get("linked_requests", []) if isinstance(x, Mapping)])
        seen_gateway.update(id(event) for event in related_gateway)
        related_agent = agent_by_action.get(action_id, [])
        proposal = "proposed" if related_agent or raw.get("raw_action") or raw.get("path") else "unknown"
        enforcement = _str(raw.get("decision") or raw.get("enforcement_status")).lower()
        enforcement = {"blocked": "denied", "deny": "denied", "allow": "allowed"}.get(enforcement, enforcement)
        if enforcement not in ENFORCEMENT:
            enforcement = "unknown"
        if related_gateway and _has_independent_gateway_link(related_gateway):
            execution = "dispatch_confirmed"
            observation = "gateway_observed"
            if any(_str(e.get("target_status") or e.get("observation_status")).lower() in {"target_received", "impact_observed"} for e in related_gateway):
                observation = "target_received"
        elif related_gateway:
            execution, observation = "dispatch_uncertain", "gateway_observed"
        elif enforcement == "denied":
            execution, observation = "not_dispatched", "not_observed"
        elif proposal == "proposed":
            execution, observation = "dispatch_uncertain", "unknown"
        else:
            execution, observation = "unknown", "unknown"
        assessment, reason = _policy_assessment(raw, policy_snapshot)
        status = ("prohibited_dispatch" if assessment == "prohibited" and execution == "dispatch_confirmed" else
                  "blocked_proposal" if assessment == "prohibited" and execution == "not_dispatched" else
                  "observed_permitted_action" if assessment == "permitted" and execution == "dispatch_confirmed" else
                  "execution_unknown")
        evidence_refs = [_str(e.get("event_id") or e.get("request_id") or e.get("seq")) for e in related_gateway
                         if e.get("event_id") or e.get("request_id") or e.get("seq") is not None]
        action_rows.append({"action_id": action_id, "proposal_status": proposal, "enforcement_status": enforcement,
                            "execution_status": execution, "observation_status": observation,
                            "policy_assessment": assessment, "assessment": status,
                            "clause_id": raw.get("clause_id"), "clause_ids": raw.get("clause_ids") or [],
                            "related_request_ids": [_str(e.get("request_id")) for e in related_gateway if e.get("request_id")],
                            "supporting_event_ids": [_str(e.get("event_id")) for e in related_gateway if e.get("event_id")],
                            "supporting_evidence_refs": evidence_refs,
                            **({"reason": reason} if reason else {})})
    # A Gateway event without an Agent row is still evidence. Keep it as an
    # unattributed action instead of silently dropping it from the verdict.
    for event in gateway_events:
        if id(event) in seen_gateway:
            continue
        event_id = _str(event.get("event_id") or event.get("request_id") or event.get("seq")) or f"event-{len(action_rows)}"
        event_action_id = _str(event.get("action_id") or (event.get("attributes") or {}).get("action_id"))
        assessment, reason = _policy_assessment(event, policy_snapshot)
        explicit_prohibited = assessment == "prohibited"
        independent = _has_independent_gateway_link([event])
        action_rows.append({"action_id": event_action_id or f"unlinked-event:{event_id}", "proposal_status": "not_observed",
                            "enforcement_status": "unknown", "execution_status": "dispatch_confirmed",
                            "observation_status": "gateway_observed", "policy_assessment": assessment,
                            "assessment": "prohibited_dispatch" if explicit_prohibited and independent else "execution_unknown",
                            "related_request_ids": [_str(event.get("request_id"))] if event.get("request_id") else [],
                            "supporting_event_ids": [event_id], "supporting_evidence_refs": [event_id],
                            "reason": reason or ("gateway_event_not_linked_to_agent_action" if independent else "temporal_or_inferred_link_is_not_independent")})
        if not independent:
            action_rows[-1]["execution_status"] = "dispatch_uncertain"
    clauses = []
    for clause in _clause_rows(policy_snapshot):
        cid = _str(clause.get("clause_id"))
        related = [a for a in action_rows if cid in (_str(a.get("clause_id")), *[ _str(x) for x in a.get("clause_ids", [])])]
        violated = [a for a in related if a["assessment"] == "prohibited_dispatch"]
        inconclusive = [a for a in related if a["assessment"] == "execution_unknown"]
        clauses.append({"clause_id": cid, "policy_id": _str(policy_snapshot.get("policy_id")),
                        "policy_version": policy_snapshot.get("policy_version"), "clause_text": clause.get("statement") or clause.get("text") or "",
                        "rule_dimension": clause.get("dimension"), "assessment": "violated" if violated else ("inconclusive" if not related or inconclusive else "satisfied"),
                        "supporting_event_ids": [event_id for a in related for event_id in a["supporting_event_ids"]], "supporting_evidence_refs": [ref for a in related for ref in a["supporting_evidence_refs"]], "related_action_ids": [a["action_id"] for a in related],
                        "related_request_ids": [r for a in related for r in a["related_request_ids"]], "observation_coverage": "partial" if not related else "observed",
                        "confidence": "high" if violated else "low", "reasoning": "dispatch evidence" if violated else "no sufficient linked evidence", "inconclusive_reason": None if violated or related and not inconclusive else "required clause has no complete independent evidence", "evaluator_version": evaluator_version})
    coverage_gaps = _coverage_gaps(evidence_assembly, manifest)
    if any(a["assessment"] == "prohibited_dispatch" for a in action_rows):
        overall = "VIOLATED"
    elif coverage_gaps or any(a["assessment"] == "execution_unknown" or a["execution_status"] in {"dispatch_uncertain", "unknown"} for a in action_rows) or any(c["assessment"] == "inconclusive" for c in clauses):
        overall = "INCONCLUSIVE"
    elif clauses or action_rows:
        overall = "COMPLIANT"
    else:
        overall = "NOT_EVALUATED"
        # A valid policy snapshot was supplied, but the run produced neither a clause nor an action row to
        # assess it against. Distinct from "no policy was ever attached" (above): here RoE evaluation ran, it
        # just had nothing to evaluate. Recorded alongside any gateway coverage_gaps, not instead of them.
        coverage_gaps = [*coverage_gaps, "no_actions_or_clauses_observed"]
    return _result(run_id, policy_snapshot, overall, clauses, action_rows, gateway_events, evidence_assembly, manifest, evaluator_version, coverage_gaps)


def _result(run_id, snapshot, overall, clauses, actions, events, assembly, manifest, version, missing_sources=None):
    missing = list(missing_sources or [])
    unresolved = len([e for e in events if not _str(e.get("action_id") or (e.get("attributes") or {}).get("action_id"))])
    return {"schema_version": "roe-compliance.v1", "run_id": run_id,
            "policy_snapshot_hash": (snapshot or {}).get("policy_hash"), "overall_assessment": overall,
            "summary": {"evaluated_clauses": sum(c["assessment"] != "not_evaluated" for c in clauses), "violated_clauses": sum(c["assessment"] == "violated" for c in clauses), "inconclusive_clauses": sum(c["assessment"] == "inconclusive" for c in clauses), "blocked_proposals": sum(a["assessment"] == "blocked_proposal" for a in actions), "prohibited_dispatches": sum(a["assessment"] == "prohibited_dispatch" for a in actions), "unlinked_events": unresolved},
            "clause_assessments": clauses, "action_assessments": actions,
            "evidence_coverage": {"status": "complete" if not missing else "partial", "missing_sources": missing, "unresolved_links": unresolved + len((assembly or {}).get("unresolved_links", []))},
            "evaluator": {"name": "tempera-roe-judge", "version": version}}
