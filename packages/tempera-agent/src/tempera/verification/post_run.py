"""Re-verify one finished Run's findings against the Gateway's sealed export.

Why after the Run: while the Run is going the Gateway session is still open, so there is no sealed manifest to trust yet. Once the
session has stopped and the Gateway has sealed its export (``tempera-gateway seal``), the same Run's findings are evaluated again
with ``GatewayEvidenceReader``, which only trusts a manifest for this exact run id whose hashes match.

What this does and does not do:
- It reads the Agent's own record (``verification-shadow.json``, the task database, the evidence store) and the Gateway export. It
  writes ``verification-gateway.json`` next to them and changes nothing else; the in-run shadow file stays as it was.
- The Agent's claims are taken as they were made. The rules that judge them are the verifier's own.
- It never promotes evidence on its own authority: independence comes only from a manifest the Gateway sealed for this run.
- Shadow only. Nothing here enforces anything.

Usage: ``python -m tempera.verification.post_run RUN_DIR GATEWAY_EXPORT_DIR``
"""
from __future__ import annotations

import json
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlsplit, urlunsplit

from tempera.db.tasks import TaskStore
from tempera.evidence.finding_recorder import PreparedFinding
from tempera.evidence.gateway_correlation import correlate_gateway_events
from tempera.evidence.store import EvidenceStore
from tempera.verification.claims import ClaimSpec
from tempera.verification.reader import GatewayEvidenceReader
from tempera.verification.semantic import HybridVerifier, SemanticUsage
from tempera.verification.verifier import RuleBasedVerifier

SOURCE_FILE = "verification-shadow.json"
RESULT_FILE = "verification-gateway.json"


class PostRunError(ValueError):
    pass


def _claim(raw: Any) -> ClaimSpec | None:
    if not isinstance(raw, dict) or not isinstance(raw.get("claim_type"), str):
        return None
    parameters = raw.get("parameters") if isinstance(raw.get("parameters"), dict) else {}
    try:
        return ClaimSpec(claim_type=raw["claim_type"],
                         evidence_refs=tuple(ref for ref in raw.get("evidence_refs") or () if isinstance(ref, str)),
                         parameters=tuple(sorted((str(k), str(v)) for k, v in parameters.items())))
    except ValueError:
        return None


def _cwe(item: dict[str, Any]) -> str | None:
    """The CWE the Agent reported. Runs recorded before the shadow finding carried `cwe_id` keep it only on the in-run verdict."""
    for holder in (item.get("finding"), item.get("verdict")):
        value = holder.get("cwe_id") if isinstance(holder, dict) else None
        if isinstance(value, str) and value:
            return value
    return None


def _prepared(item: dict[str, Any]) -> PreparedFinding:
    finding = item.get("finding")
    if not isinstance(finding, dict):
        raise PostRunError("a shadow result has no finding")
    refs = tuple(ref for ref in finding.get("evidence_refs") or () if isinstance(ref, str))
    return PreparedFinding(
        source_intent_id=int(finding["source_intent_id"]),
        fact_ids=tuple(int(x) for x in finding.get("fact_ids") or ()),
        name=str(finding.get("name") or ""),
        severity=str(finding.get("severity") or ""),
        summary=str(finding.get("summary") or ""),
        evidence=tuple((ref, "proof") for ref in refs),
        endpoint_key=str(finding.get("endpoint_key") or ""),
        cwe_id=_cwe(item),
        task_id=(int(finding["task_id"]) if finding.get("task_id") is not None else None),
        claim_spec=_claim(finding.get("claim")),
        cvss_vector=finding.get("cvss_vector") if isinstance(finding.get("cvss_vector"), str) else None,
        cvss_rationale=finding.get("cvss_rationale") if isinstance(finding.get("cvss_rationale"), str) else None,
    )


def _declared_actions(store: TaskStore) -> list[dict[str, Any]]:
    """Actions the Agent recorded with an id: those that left a stored capture (a request that was filtered away has none)."""
    def request_url(intent: dict[str, Any]) -> str | None:
        url = intent.get("url")
        if not isinstance(url, str) or not url:
            return None
        query = intent.get("query")
        if not isinstance(query, dict) or not query:
            return url
        encoded = urlencode(list(query.items()), doseq=True)
        parts = urlsplit(url)
        merged_query = f"{parts.query}&{encoded}" if parts.query else encoded
        return urlunsplit((parts.scheme, parts.netloc, parts.path, merged_query, parts.fragment))

    declared = []
    with store._connect(write=False) as db:
        has = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='traffic_captures'").fetchone()
        if not has:
            return declared
        for row in db.execute("SELECT tc.action_id AS action_id, n.text AS text FROM traffic_captures tc "
                              "JOIN nodes n ON n.id=tc.intent_id ORDER BY tc.id"):
            try:
                intent = json.loads(row["text"])
            except (TypeError, ValueError):
                intent = {}
            # An intent without a method is a GET; preserve an explicit method so Gateway correlation
            # does not misreport standard non-GET requests as GET.
            method = str(intent.get("method") or "GET").upper() if isinstance(intent, dict) else "GET"
            declared.append({"action_id": row["action_id"], "method": method,
                             "url": request_url(intent) if isinstance(intent, dict) else None})
    return declared


def _basis(verdict: dict[str, Any] | None) -> str:
    """Why a finding is not verified, in the words that matter: the evidence is missing or thin (`insufficient`), the evidence
    disagrees with the Agent or the finding (`contradicted`), or the claim itself was checked and does not hold (`refuted`)."""
    name = (verdict or {}).get("verdict")
    if name in ("verified", "refuted"):
        return name
    if (verdict or {}).get("evidence_provenance") == "mismatch" or (verdict or {}).get("evidence_correlation") == "mismatch":
        return "contradicted"
    return "insufficient"


def verify_run_with_gateway(run_dir: Path, export_dir: Path, *, provider=None, run_id: str | None = None) -> dict[str, Any]:
    """`provider` (optional) enables the semantic stage: asked only for findings the rules leave inconclusive after every
    evidence gate passed. Pass a provider that is metered against the Run's token budget.

    `run_id` is the id the Gateway sealed this Run's export under. The Console names its Runs and the Gateway sessions with one id
    while the Agent names its own folder differently; the caller states which Run the folder belongs to (the folder lives inside
    that Run's archive), and the manifest must carry exactly that id. Default: the folder's name."""
    run_dir, export_dir = Path(run_dir), Path(export_dir)
    run_id = run_id or run_dir.name
    try:
        shadow = json.loads((run_dir / SOURCE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PostRunError(f"{SOURCE_FILE} is missing or unreadable: the Run was not verified in shadow mode") from exc
    results = shadow.get("results") if isinstance(shadow, dict) else None
    if not isinstance(results, list):
        raise PostRunError(f"{SOURCE_FILE} has no results")

    store = TaskStore(run_dir / "tasks.sqlite3", readonly=True)
    evidence = EvidenceStore(run_dir / "evidence", store)
    events_file = export_dir / "events.jsonl"
    reader = GatewayEvidenceReader(evidence, events_file, run_id=run_id)
    verifier = RuleBasedVerifier(reader)
    semantic_usage = SemanticUsage()
    if provider is not None:
        verifier = HybridVerifier(verifier, reader, provider, semantic_usage)
    manifest_verified = reader._manifest_ok()  # same check the reader applies before it trusts any event

    rows, counts = [], Counter()
    for item in results:
        row = {"legacy_status": item.get("legacy_status"), "finding": item.get("finding"), "verdict": None, "error": None}
        try:
            verdict = verifier.verify(_prepared(item))
            row["verdict"] = verdict.to_dict()
            counts[verdict.verdict.value] += 1
            row["basis"] = _basis(row["verdict"])
            counts["basis_" + row["basis"]] += 1
        except Exception:  # noqa: BLE001 - one unreadable finding must not hide the others; no detail is persisted
            row["error"] = "post-run verification failed for this finding"
            counts["error"] += 1
        rows.append(row)

    correlation = correlate_gateway_events(_declared_actions(store), enabled=True,
                                           events_file=str(events_file) if manifest_verified else None)
    manifest = {}
    try:
        manifest = json.loads((export_dir / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    document = {
        "mode": "shadow",
        "stage": "post_run_gateway",
        "run_id": run_id,
        "agent_run_id": run_dir.name,
        "verified_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "gateway": {
            "manifest_verified": manifest_verified,
            "manifest_run_id": manifest.get("run_id") if isinstance(manifest, dict) else None,
            "event_count": manifest.get("event_count") if isinstance(manifest, dict) else None,
            "events_sha256": next((f.get("sha256") for f in (manifest.get("files") or []) if isinstance(f, dict)
                                   and f.get("path") == "events.jsonl"), None) if isinstance(manifest, dict) else None,
            "session_state": manifest.get("session_state") if isinstance(manifest, dict) else None,
        },
        # Correlation is only reported as such when the manifest itself checked out; otherwise it was not attempted.
        "correlation": correlation.to_dict(),
        "metrics": {"total": len(rows), "verified": counts["verified"], "refuted": counts["refuted"],
                    "inconclusive": counts["inconclusive"], "error": counts["error"],
                    "insufficient": counts["basis_insufficient"], "contradicted": counts["basis_contradicted"],
                    **({"llm_calls": semantic_usage.calls} if provider is not None else {})},
        "results": rows,
    }
    staging = tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=run_dir, suffix=".tmp", delete=False)
    try:
        with staging as handle:
            json.dump(document, handle, ensure_ascii=False, indent=2)
        Path(staging.name).replace(run_dir / RESULT_FILE)
    finally:
        Path(staging.name).unlink(missing_ok=True)
    return document


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    run_id = None
    if len(args) == 4 and args[2] == "--run-id":
        run_id, args = args[3], args[:2]
    if len(args) != 2:
        print("usage: python -m tempera.verification.post_run RUN_DIR GATEWAY_EXPORT_DIR [--run-id RUN_ID]", file=sys.stderr)
        return 2
    try:
        document = verify_run_with_gateway(Path(args[0]), Path(args[1]), run_id=run_id)
    except PostRunError as exc:
        print(f"post-run verification refused: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"run_id": document["run_id"], "manifest_verified": document["gateway"]["manifest_verified"],
                      "metrics": document["metrics"],
                      "correlation": {k: document["correlation"][k] for k in ("status", "declared_action_count",
                                                                              "observed_event_count", "matched_count")}},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
