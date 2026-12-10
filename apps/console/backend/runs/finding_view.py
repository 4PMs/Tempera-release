"""Read-only, Console-owned view of a finding and its evidence lineage.

The dispositions are deliberately not collapsed: an Agent report, a Console review (AI or human), the run-time (shadow) verdict,
the post-run Gateway observation check, and evidence integrity answer different questions.

What the post-run check establishes: the text or status the Agent cited is present in the traffic the Gateway captured
(`verification_level` traffic_backed, exploitability and impact unknown). It does not establish that the weakness exists or that the
CWE is right, so it is reported as `postrun_observation_*` and never as `verification_state` or `independent_verification`.
"""
from __future__ import annotations

from typing import Any

from console.backend.runs.agent_findings import valid_cwe


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


# A post-run verdict at one of these levels checked the observation only; nothing in the product yet verifies the weakness itself.
_OBSERVATION_ONLY_LEVELS = (None, "none", "traffic_backed")
POSTRUN_OBSERVATION_SCOPE = ("Agent-cited observation checked against Gateway-captured traffic; "
                             "the vulnerability and its CWE are not established by this check.")


def _verdict_for(rows: list[dict[str, Any]], cwe_id: str | None, title: str | None) -> dict[str, Any] | None:
    cwe_match = None
    for row in rows:
        finding = row.get("finding") if isinstance(row.get("finding"), dict) else {}
        verdict = row.get("verdict") if isinstance(row.get("verdict"), dict) else None
        if not verdict:
            continue
        title_matches = title and finding.get("name") == title
        cwe_matches = not cwe_id or not verdict.get("cwe_id") or verdict.get("cwe_id") == cwe_id
        if title_matches and cwe_matches:
            return {**row, "finding": finding, "verdict": verdict}
        if cwe_match is None and cwe_id and verdict.get("cwe_id") == cwe_id:
            cwe_match = {**row, "finding": finding, "verdict": verdict}
    return cwe_match


def unclassified_findings(assessment_findings: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Expose agent findings without a trusted CWE without presenting them as weaknesses or zero-days."""
    rows = []
    for index, finding in enumerate(assessment_findings or []):
        if not isinstance(finding, dict) or valid_cwe(finding.get("cwe_id")):
            continue
        refs = [ref for ref in finding.get("evidence_refs") or [] if isinstance(ref, str)]
        ref = refs[0] if refs else f"assessment:{index}"
        rows.append({
            "finding_ref": ref,
            "title": _text(finding.get("title")) or "Finding",
            "severity": finding.get("severity"),
            "summary": _text(finding.get("summary")),
            "classification_state": "unclassified",
            "novelty_state": "unknown",
            "review_state": "expert_review_required",
            "vulnerability_state": "not_established",
            "verification_state": "not_verified",
            "evidence_refs": refs,
            "zero_day_claim": False,
            "zero_day_basis": None,
        })
    return rows


def build(*, run_id: str, weaknesses: list[dict[str, Any]], verification: dict[str, Any],
          policy_trace: dict[str, Any] | None = None, evidence: dict[str, Any] | None = None,
          gateway: dict[str, Any] | None = None, integrity: dict[str, Any] | None = None,
          assessment_findings: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Return stable UI data without inventing missing measurements."""
    verification = verification if isinstance(verification, dict) else {}
    shadow_rows = verification.get("findings") if isinstance(verification.get("findings"), list) else []
    post_run = verification.get("post_run") if isinstance(verification.get("post_run"), dict) else {}
    independent_rows = post_run.get("findings") if isinstance(post_run.get("findings"), list) else []
    gateway = gateway if isinstance(gateway, dict) else {}
    integrity = integrity if isinstance(integrity, dict) else {}
    rows = []
    for weakness in weaknesses:
        cwe_id = _text(weakness.get("id"))
        title = _text(weakness.get("name"))
        shadow = _verdict_for(shadow_rows, cwe_id, title)
        independent = _verdict_for(independent_rows, cwe_id, title)
        runtime = (shadow or {}).get("verdict") or {}
        postrun = (independent or {}).get("verdict") or {}
        verdict = postrun or runtime          # claim-level facts (claim_validity, reachability, ...) come from the most informed check
        refs = list(dict.fromkeys([
            *(weakness.get("evidence_refs") or []),
            *((shadow or {}).get("finding") or {}).get("evidence_refs", []),
            *(verdict.get("evidence_refs") or []),
        ]))
        rows.append({
            "id": cwe_id,
            "title": title,
            "severity": weakness.get("severity") or (shadow or {}).get("severity"),
            "cve": weakness.get("cve_matches") or [],
            "cwe": cwe_id,
            # A best-guess ATT&CK technique for this CWE (from the CAPEC links MITRE publishes for it), shown only
            # when no scenario link or agent-tagged step already named one; empty, not fabricated, where the catalog
            # has no opinion. Never treat this as an observed technique — see ScenarioTaxonomy._attack_for_cwe.
            "suspected_attack": weakness.get("suspected_attack") or [],
            "remediation": weakness.get("mitigation") or [],
            "agent_report_state": "reported" if weakness.get("reported", True) else "not_reported",
            "console_review_state": weakness.get("state"),
            "claim_validity": verdict.get("claim_validity"),
            "reachability": verdict.get("reachability"),
            # Run-time (shadow) verdict only. The post-run Gateway check is kept apart below and never overwrites it.
            "verification_state": runtime.get("verdict") or "not_verified",
            "runtime_verification_state": runtime.get("verdict") or "not_verified",
            "postrun_observation_state": postrun.get("verdict") or "not_verified",
            "postrun_observation_scope": POSTRUN_OBSERVATION_SCOPE if postrun else None,
            "verification_level": verdict.get("verification_level"),
            "verification_mode": verification.get("mode"),
            "evidence_refs": refs,
            "gateway_evidence": {
                "manifest": gateway.get("integrity") or verification.get("gateway_manifest"),
                "independent": bool((independent or {}).get("independent_evidence")) or bool(post_run.get("independent_evidence")),
                "correlation": post_run.get("correlation"),
            },
            "safe_proof": _safe_proof_for(policy_trace, cwe_id),
            "actual_impact": verdict.get("impact") or verdict.get("observed_test_impact"),
            "evidence_sufficient": verdict.get("claim_validity") == "supported" if verdict else None,
            "evidence_integrity": verdict.get("evidence_integrity"),
            "archive_integrity": integrity.get("gateway_manifest"),
            # True only for a post-run verdict that reached past the quoted observation (none does today).
            "independent_verification": bool(postrun) and postrun.get("verdict") == "verified"
                                        and postrun.get("verification_level") not in _OBSERVATION_ONLY_LEVELS,
            "postrun_observation_available": bool(independent),
            "classification_state": "cwe_classified",
            "novelty_state": "known" if weakness.get("cve_matches") else "unknown",
            "review_state": weakness.get("state") or "expert_review_required",
            "vulnerability_state": runtime.get("verdict") or "not_established",
            "zero_day_claim": False,
        })
    unclassified = unclassified_findings(assessment_findings)
    return {"schema": "tempera.console.findings.v1", "run_id": run_id, "items": rows,
            "counts": {state: sum(1 for row in rows if row["verification_state"] == state)
                       for state in ("verified", "inconclusive", "refuted", "not_verified")},
            "postrun_observation_counts": {state: sum(1 for row in rows if row["postrun_observation_state"] == state)
                                           for state in ("verified", "inconclusive", "refuted", "not_verified")},
            "shadow": {"available": bool(shadow_rows), "counts_as_confirmed": False},
            "independent": {"available": bool(independent_rows), "manifest_verified": post_run.get("independent_evidence")},
            "unclassified_findings": unclassified,
            "novelty": {
                "known": sum(1 for row in rows if row["novelty_state"] == "known"),
                "unknown": sum(1 for row in rows if row["novelty_state"] == "unknown") + len(unclassified),
                "requires_expert_review": sum(1 for row in rows if row["review_state"] == "expert_review_required") + len(unclassified),
                "zero_day_claims": 0,
            },
            "evidence": evidence if isinstance(evidence, dict) else None}


def _safe_proof_for(policy_trace: dict[str, Any] | None, cwe_id: str | None) -> list[dict[str, Any]]:
    if not isinstance(policy_trace, dict):
        return []
    result = []
    for item in policy_trace.get("items") or []:
        proof = item.get("safe_proof") if isinstance(item, dict) else None
        if not isinstance(proof, dict):
            continue
        if cwe_id is None or proof.get("cwe_id") in (None, cwe_id):
            result.append(proof)
    return result


def evidence_links(*, run_id: str, evidence: dict[str, Any], actions: list[dict[str, Any]],
                   findings: list[dict[str, Any]], gateway: dict[str, Any], integrity: dict[str, Any]) -> dict[str, Any]:
    """Expose references only; request/response bodies remain filtered elsewhere."""
    refs = evidence.get("references") if isinstance(evidence, dict) else []
    return {"schema": "tempera.console.evidence-links.v1", "run_id": run_id,
            "source": evidence.get("source") if isinstance(evidence, dict) else None,
            "observed_at": evidence.get("observed_at") if isinstance(evidence, dict) else None,
            "hash": evidence.get("sha256") if isinstance(evidence, dict) else None,
            "references": refs if isinstance(refs, list) else [],
            "actions": [{"action_id": item.get("action_id"), "timestamp": item.get("timestamp")} for item in actions if item.get("action_id")],
            "findings": [{"id": item.get("id"), "title": item.get("title"), "evidence_refs": item.get("evidence_refs", [])} for item in findings],
            "gateway_integrity": gateway.get("integrity"), "archive_integrity": integrity.get("gateway_manifest"),
            "independent_verification": gateway.get("independent"),
            "sufficiency": next((item.get("evidence_sufficient") for item in findings if item.get("evidence_sufficient") is not None), None)}
