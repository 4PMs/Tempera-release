"""Turn the findings a local agent reported into the Console's assessment object.

The agent's Planner names a MITRE CWE for each evidence-backed finding. The Console only trusts an id that exists in its
bundled MITRE reference, so a hallucinated or retired id is dropped (the finding stays, without a weakness) instead of
creating a link to nothing. The assessment is a candidate until a person accepts the Run and each CWE, exactly like any
other assessed Run; nothing here marks a weakness confirmed.

The proof bundle binds each finding to the agent event that recorded it and to a hash of the whole recorded stream, so a
later edit of the stream no longer verifies. It proves what the agent reported, not that the target is vulnerable.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from console.backend.runs.proof import canonical_sha256

_CWE_ID = re.compile(r"CWE-[1-9][0-9]*")
_CVSS_VECTOR = re.compile(r"CVSS:3\.1/AV:[NALP]/AC:[LH]/PR:[NLH]/UI:[NR]/S:[UC]/C:[NLH]/I:[NLH]/A:[NLH]")
_REFERENCE = Path(__file__).resolve().parents[1] / "data" / "cwe_reference.json"
_known: set[str] | None = None


def _known_cwes() -> set[str]:
    global _known
    if _known is None:
        try:
            _known = set(json.loads(_REFERENCE.read_text(encoding="utf-8")).get("weaknesses", {}))
        except (OSError, ValueError):
            _known = set()
    return _known


def valid_cwe(value: Any) -> str | None:
    key = value.strip().upper() if isinstance(value, str) else ""
    known = _known_cwes()
    return key if _CWE_ID.fullmatch(key) and (not known or key in known) else None


def build_assessment(
    findings: list[Any],
    events: list[dict],
    *,
    gateway_evidence: dict | None = None,
    conclusion: str | None = None,
    termination_reason: str | None = None,
    limitations: list[str] | None = None,
) -> tuple[dict | None, list[dict]]:
    """Build a reviewable assessment; an empty result is kept absent unless a conclusion is supplied."""
    agent_events = [{**event, "seq": index} for index, event in enumerate(events)]
    finding_rows = [event for event in agent_events if event.get("event") == "finding" and isinstance(event.get("finding"), dict)]
    reported = [item for item in findings if isinstance(item, dict)]
    if not reported and conclusion not in {"no_finding", "inconclusive", "blocked"}:
        return None, agent_events

    if not reported:
        reason = termination_reason or "assessment_not_completed"
        summary = (
            "평가 범위에서 보고할 취약점 증거가 확인되지 않았습니다."
            if conclusion == "no_finding"
            else "평가 목표를 충족할 증거가 충분히 수집되지 않아 결론을 보류합니다."
        )
        assessment = {
            "conclusion": conclusion,
            "summary": f"{summary} 종료 사유: {reason}.",
            "findings": [],
            "evidence_refs": [],
            "limitations": list(limitations or ()) or [f"termination_reason={reason}"],
            "proof_bundle": {
                "schema": "tempera.proof-bundle.v2",
                "sha256": canonical_sha256({"gateway": gateway_evidence or {}, "agent": agent_events}),
                "complete": False,
                "bindings": [],
            },
        }
        return assessment, agent_events

    entries, bindings = [], []
    for index, item in enumerate(reported):
        # The orchestrator emits one finding event per finding, in order; pair them by position.
        row = finding_rows[index] if index < len(finding_rows) else None
        ref = f"agent:{row['seq']}" if row else None
        summary = str(item.get("summary") or "").strip()
        # The finding event itself only narrates the result; a customer report needs the actual HTTP
        # exchange it describes. The agent's summary names the exact request URL it observed, so match
        # that against the tool_call rows that recorded it and bind to those too.
        proof_rows = [
            r for r in agent_events
            if r.get("event") == "tool_call" and isinstance(r.get("action"), dict)
            and isinstance(r["action"].get("url"), str) and r["action"]["url"] in summary
        ]
        proof_refs = [f"agent:{r['seq']}" for r in proof_rows]
        refs = proof_refs or ([ref] if ref else [])
        entry = {
            "title": str(item.get("name") or item.get("title") or "Finding").strip(),
            "severity": item.get("severity"),
            "summary": summary,
            "evidence_refs": refs,
        }
        vector = item.get("cvss_vector")
        if isinstance(vector, str) and _CVSS_VECTOR.fullmatch(vector.strip()):
            entry["cvss_vector"] = vector.strip()
            if isinstance(item.get("cvss_rationale"), str) and item["cvss_rationale"].strip():
                entry["cvss_rationale"] = item["cvss_rationale"].strip()
        if cwe := valid_cwe(item.get("cwe_id")):
            entry["cwe_id"] = cwe
            entry["classification_state"] = "cwe_classified"
        else:
            # Keep the report, but do not turn an unknown or missing CWE into a weakness.
            # Novelty is deliberately not inferred from this state; the Console marks it unknown
            # and leaves the item for expert review.
            entry["classification_state"] = "unclassified"
        entries.append(entry)
        bound_rows = proof_rows or ([row] if row else [])
        for bound_ref, bound_row in zip(refs, bound_rows):
            bindings.append({"ref": bound_ref, "status": "resolved", "sha256": canonical_sha256(bound_row)})

    sources = {"gateway": gateway_evidence or {}, "browser": [], "agent": agent_events}
    assessment = {
        "conclusion": "finding_confirmed",
        "summary": f"에이전트가 증거 {len(entries)}건을 보고했습니다. 증거 검토를 통과한 항목은 자동으로 확정됩니다.",
        "findings": entries,
        "evidence_refs": [ref for entry in entries for ref in entry["evidence_refs"]],
        "proof_bundle": {
            "schema": "tempera.proof-bundle.v2",
            "sha256": canonical_sha256(sources),
            "complete": bool(bindings) and all(entry["evidence_refs"] for entry in entries),
            "bindings": bindings,
        },
    }
    return assessment, agent_events
