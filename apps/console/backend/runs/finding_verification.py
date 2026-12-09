"""What the Agent's verifier said about each finding of a Run, read from verification-shadow.json.

Rules this module keeps:
- A shadow verdict is advisory. ``counts_as_confirmed`` is always False: a finding becomes confirmed only the
  way the Console already decides it (an assessment a person accepted), never from this file.
- Having evidence is not a verdict. ``evidence_present`` and ``verification_state`` are separate fields, and the
  state comes from the verifier's verdict alone. No verdict, or a verifier error, is ``not_verified``.
- The verdict is passed through as the Agent wrote it; nothing here re-derives or upgrades it.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from console.backend.runs import finding_identity, gateway_closure

FILE = "verification-shadow.json"
MAX_BYTES = 8 * 1024 * 1024
STATES = ("verified", "refuted", "inconclusive")


def _base(root: Path, name: str) -> Path:
    """Where the Agent wrote `name`: the archive itself (an exported Run), or, for a Run this Console ran, the Agent's own run
    folder inside it (agent/runs/<id>/). Looking only at the top left the whole view empty for local Runs."""
    if (root / name).is_file():
        return root
    runs = root / "agent" / "runs"
    try:
        folders = sorted(path for path in runs.iterdir() if path.is_dir() and (path / name).is_file())
    except OSError:
        return root
    return folders[0] if len(folders) == 1 else root


def _load(root: Path) -> dict[str, Any]:
    path = _base(root, FILE) / FILE
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_BYTES:
            return {}
        value = json.loads(path.read_bytes())
    except (OSError, ValueError, UnicodeError):
        return {}
    return value if isinstance(value, dict) else {}


def _finding(item: Any, mode: str | None = None) -> dict[str, Any] | None:
    if not isinstance(item, dict):
        return None
    finding = item.get("finding") if isinstance(item.get("finding"), dict) else {}
    verdict = item.get("verdict") if isinstance(item.get("verdict"), dict) else None
    named = verdict.get("verdict") if verdict else None
    refs = [ref for ref in finding.get("evidence_refs") or [] if isinstance(ref, str)]
    return {
        "name": finding.get("name"),
        "severity": finding.get("severity"),
        "endpoint_key": finding.get("endpoint_key"),
        "evidence_refs": refs,
        "evidence_present": bool(refs),
        "legacy_status": item.get("legacy_status"),
        "claim": finding.get("claim") if isinstance(finding.get("claim"), dict) else None,
        "source_intent_id": finding.get("source_intent_id"),
        "fact_ids": finding.get("fact_ids") if isinstance(finding.get("fact_ids"), list) else [],
        "cwe_id": verdict.get("cwe_id") if verdict and isinstance(verdict.get("cwe_id"), str) else None,
        "verdict": verdict,
        "verification_state": named if named in STATES else "not_verified",
        "claim_validity": verdict.get("claim_validity") if verdict else None,
        "reachability": verdict.get("reachability") if verdict else None,
        "verification_level": verdict.get("verification_level") if verdict else None,
        "verification_mode": mode,
        "actual_impact": verdict.get("impact") if verdict else None,
        "evidence_integrity": verdict.get("evidence_integrity") if verdict else None,
        "error": item.get("error") if isinstance(item.get("error"), str) else None,
    }


POST_RUN_FILE = "verification-gateway.json"


def _post_run(root: Path) -> dict[str, Any] | None:
    """The same Run verified again against the Gateway's sealed export (written by the Agent's post-run step), if there is one.

    ``independent_evidence`` is true only when the manifest the Gateway sealed for this Run checked out. A verdict here is still
    shadow and still not a confirmation.
    """
    path = _base(root, POST_RUN_FILE) / POST_RUN_FILE
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_BYTES:
            return None
        data = json.loads(path.read_bytes())
    except (OSError, ValueError, UnicodeError):
        return None
    if not isinstance(data, dict):
        return None
    gateway = data.get("gateway") if isinstance(data.get("gateway"), dict) else {}
    correlation = data.get("correlation") if isinstance(data.get("correlation"), dict) else {}
    return {
        "stage": data.get("stage") if isinstance(data.get("stage"), str) else None,
        "verified_at": data.get("verified_at") if isinstance(data.get("verified_at"), str) else None,
        "independent_evidence": gateway.get("manifest_verified") is True,
        "gateway": {key: gateway.get(key) for key in ("manifest_verified", "manifest_run_id", "event_count", "events_sha256",
                                                       "session_state")},
        "correlation": {key: correlation.get(key) for key in ("status", "declared_action_count", "observed_event_count",
                                                               "matched_count", "unmatched_declared_count",
                                                               "unexpected_observed_count", "mismatch_count")},
        "metrics": data.get("metrics") if isinstance(data.get("metrics"), dict) else None,
        "findings": (observations := [row for row in (_finding(item, data.get("mode") if isinstance(data.get("mode"), str) else None) for item in data.get("results") or []) if row is not None]),
        "unique_findings": (unique := finding_identity.merge(observations)),
        "counts": finding_identity.counts(observations, unique),
    }


def read(root: Path) -> dict[str, Any]:
    """The verifier's results for a Run, or an empty view when it recorded none."""
    data = _load(root)
    mode = data.get("mode") if isinstance(data.get("mode"), str) else None
    findings = [row for row in (_finding(item, mode) for item in data.get("results") or []) if row is not None]
    return {
        "mode": mode,
        "counts_as_confirmed": False,
        "metrics": data.get("metrics") if isinstance(data.get("metrics"), dict) else None,
        # Every observation, as recorded. "metrics" above counts these; "counts" below counts the findings they add up to.
        "findings": findings,
        "unique_findings": (unique := finding_identity.merge(findings)),
        "counts": finding_identity.counts(findings, unique),
        "post_run": _post_run(root),
        # How the Gateway evidence was closed (session, seal, integrity, verification), exactly as far as it got.
        "closure": gateway_closure.read(root),
    }


def summarize(cwe_id: str, run_ids, roots: dict[str, Path]) -> dict[str, Any]:
    """What the run-time (shadow) verification says about one CWE across the given Runs; the post-run Gateway observation check is not counted here, for the Findings list.

    Counts the merged findings of those Runs that carry this CWE, by the verifier's state, as recorded. ``runs`` is how many of the
    Runs were looked at and ``with_results`` how many of them had a verification record for this CWE at all: a CWE nobody verified is
    ``findings == 0``, which is not a verdict and never reads as refuted or as a false positive. The CWE is recorded in the verdict, so a
    finding the verifier left without a verdict cannot be placed under a CWE and is not counted here (the Run's own panel lists it).
    """
    counts = {state: 0 for state in (*STATES, "not_verified")}
    looked = with_results = 0
    for run_id in dict.fromkeys(run_ids or ()):
        root = roots.get(run_id)
        if root is None:
            continue
        looked += 1
        hits = [row for row in read(root)["unique_findings"] if cwe_id in (row.get("cwe_ids") or [])]
        with_results += bool(hits)
        for row in hits:
            counts[row["verification_state"] if row["verification_state"] in counts else "not_verified"] += 1
    return {"findings": sum(counts.values()), **counts, "runs": looked, "with_results": with_results}
