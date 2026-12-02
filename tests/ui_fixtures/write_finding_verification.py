"""TEST FIXTURE ONLY: writes the two verification files of a Run folder so the Findings screens can be looked at in each state.

These are not Runs, results or measurements. They are made for a throw-away Console state (a copy), never for /state of an installation,
and nothing here may be counted in an evaluation. The shapes are the Agent's own (`FindingVerdict.to_dict()` inside
`verification-shadow.json` and the post-run `verification-gateway.json`), so the Console reads them the way it reads a real Run.

    python tests/ui_fixtures/write_finding_verification.py <folder holding the Agent's run files> mixed|insufficient|none
"""
import json
import sys
from pathlib import Path

RUN = "edf4157d819244da96bd679a764c8b2d"


def verdict(state, **fields):
    base = {"verdict": state, "evidence_integrity": "valid", "evidence_provenance": "independent_confirmed",
            "evidence_correlation": "matched", "claim_validity": "supported", "reachability": "observed",
            "exploitability": "unknown", "potential_impact": "unknown", "observed_test_impact": "not_observed",
            "verification_level": "traffic_backed", "impact": "none", "roe_compliance": "compliant",
            "rule_id": "http.status_equals.v1", "rule_version": "1", "reasons": []}
    return {**base, **fields}


def row(name, severity, endpoint, cwe, claim, verdict_body, *, refs=("a" * 64,), error=None, legacy="confirmed"):
    return {"legacy_status": legacy,
            "finding": {"name": name, "severity": severity, "endpoint_key": endpoint, "evidence_refs": list(refs), "claim": claim},
            "verdict": dict(verdict_body, cwe_id=cwe) if verdict_body else None, "error": error}


SCENARIOS = {
    "mixed": [
        row("Missing authentication on record deletion", "high", "endpoint:http://t/app/records/delete", "CWE-306",
            {"type": "http_status", "status_code": 200},
            verdict("verified", reasons=["the Gateway saw the declared request and a 200 answer"])),
        row("Debug variables exposed", "medium", "endpoint:http://t/app/debug/vars", "CWE-200",
            {"type": "exposure_signature", "signature": "debug_vars"},
            verdict("inconclusive", evidence_provenance="agent_only", evidence_correlation="missing", reachability="unknown",
                    verification_level="none", reasons=["independent Gateway provenance and endpoint correlation are unavailable", "no Gateway event matches the declared request"])),
        row("SQL injection in search", "high", "endpoint:http://t/app/search", "CWE-89",
            {"type": "http_body_contains", "marker": "syntax error"},
            verdict("refuted", claim_validity="refuted", evidence_correlation="mismatch",
                    reasons=["the stored response does not contain the claimed marker"])),
        row("Verbose error message", "low", "endpoint:http://t/app/error", "CWE-209", {"type": "http_status", "status_code": 500},
            None, error="shadow verifier failed"),
    ],
    "insufficient": [
        row("Missing authentication on record deletion", "high", "endpoint:http://t/app/records/delete", "CWE-306",
            {"type": "http_status", "status_code": 200},
            verdict("inconclusive", evidence_integrity="missing", evidence_provenance="unavailable", evidence_correlation="missing",
                    reachability="unknown", verification_level="none", reasons=["the Gateway export for this Run is not available"]),
            refs=()),
    ],
    "none": [],
}


def main(folder: Path, scenario: str) -> None:
    results = SCENARIOS[scenario]
    count = lambda state: sum(1 for r in results if (r["verdict"] or {}).get("verdict") == state)
    metrics = {"total": len(results), "verified": count("verified"), "refuted": count("refuted"), "inconclusive": count("inconclusive"),
               "llm_calls": 0, "additional_target_requests": 0}
    (folder / "verification-shadow.json").write_text(json.dumps({"mode": "shadow", "metrics": metrics, "results": results}), encoding="utf-8")
    sealed = scenario != "insufficient"
    (folder / "verification-gateway.json").write_text(json.dumps({
        "mode": "shadow", "stage": "post_run_gateway", "run_id": RUN, "agent_run_id": folder.name, "verified_at": "2026-12-02T06:31:30+00:00",
        "gateway": {"manifest_verified": sealed, "manifest_run_id": RUN, "event_count": 5 if sealed else 0, "events_sha256": "4e" * 32,
                    "session_state": "stopped"},
        "correlation": {"status": "matched" if sealed else "unavailable", "declared_action_count": 5, "observed_event_count": 5 if sealed else 0,
                        "matched_count": 4 if sealed else 0, "unmatched_declared_count": 1 if sealed else 5, "unexpected_observed_count": 0,
                        "mismatch_count": 0},
        "metrics": metrics, "results": results}), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
