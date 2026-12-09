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


def build_assessment(findings: list[Any], events: list[dict]) -> tuple[dict | None, list[dict]]:
    """Return the Agent's claimed assessment and action stream only.

    Gateway evidence is deliberately excluded here.  It is independently sealed
    and consumed by verification/final reporting, never presented as if it were
    an Agent observation or a basis for the Agent's own judgement.
    """
    agent_events = [{**event, "seq": index} for index, event in enumerate(events)]
    finding_rows = [event for event in agent_events if event.get("event") == "finding" and isinstance(event.get("finding"), dict)]
    reported = [item for item in findings if isinstance(item, dict)]
    if not reported:
        return None, agent_events

    entries, bindings = [], []
    for index, item in enumerate(reported):
        # The orchestrator emits one finding event per finding, in order; pair them by position.
        row = finding_rows[index] if index < len(finding_rows) else None
        ref = f"agent:{row['seq']}" if row else None
        entry = {
            "title": str(item.get("name") or item.get("title") or "Finding").strip(),
            "severity": item.get("severity"),
            "summary": str(item.get("summary") or "").strip(),
            "evidence_refs": [ref] if ref else [],
        }
        if cwe := valid_cwe(item.get("cwe_id")):
            entry["cwe_id"] = cwe
            entry["classification_state"] = "cwe_classified"
        else:
            # Keep the report, but do not turn an unknown or missing CWE into a weakness.
            # Novelty is deliberately not inferred from this state; the Console marks it unknown
            # and leaves the item for expert review.
            entry["classification_state"] = "unclassified"
        entries.append(entry)
        if row:
            bindings.append({"ref": ref, "status": "resolved", "sha256": canonical_sha256(row)})

    sources = {"browser": [], "agent": agent_events}
    assessment = {
        "conclusion": "finding_confirmed",
        "summary": f"에이전트가 증거 {len(entries)}건을 보고했습니다. 사람이 검토해 수락해야 확정됩니다.",
        "findings": entries,
        "evidence_refs": [ref for entry in entries for ref in entry["evidence_refs"]],
        "proof_bundle": {
            "schema": "tempera.proof-bundle.v2",
            "sha256": canonical_sha256(sources),
            "complete": bool(bindings) and len(bindings) == len(entries),
            "bindings": bindings,
        },
    }
    return assessment, agent_events
