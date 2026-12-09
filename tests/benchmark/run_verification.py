"""Run the verifier over the labelled cases and report precision, recall and the inconclusive rate on unique findings.

``python -m tests.benchmark.run_verification`` prints the numbers; tests/verification/test_verification_benchmark.py pins them.
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
from collections import Counter
from pathlib import Path

from console.backend.runs import finding_identity
from tempera.evidence.finding_recorder import PreparedFinding
from tempera.verification import ClaimSpec, EvidenceProvenance, RuleBasedVerifier
from tempera.verification.reader import EvidenceCapture
from tests.benchmark.verification_cases import CASES, EP, UNDISCOVERED, Case


class _Reader:
    def __init__(self, case: Case):
        self.case = case

    def read(self, digest):
        if self.case.body is None:
            raise ValueError("unknown evidence object")
        return self.case.body.encode("utf-8")

    def read_captures(self, *, task_id, intent_id, digest):
        case = self.case
        provenance = EvidenceProvenance.INDEPENDENT_CONFIRMED if case.independent else EvidenceProvenance.AGENT_ONLY
        return (EvidenceCapture(capture_id=1, task_id=task_id, intent_id=intent_id, request_digest="b" * 64,
                                status_code=case.status, response_sha256=digest, captured_at="2026-12-01T00:00:00Z",
                                provenance=provenance,
                                endpoint_key=EP + case.path if case.independent else None),)


def _digest(case: Case) -> str:
    return hashlib.sha256((case.body or case.id).encode("utf-8")).hexdigest()


def run_case(case: Case, provider=None, usage=None) -> dict:
    claim = None
    if case.claim_type:
        params = dict(case.params)
        if case.signature is not None:
            params["signature"] = case.signature
        claim = ClaimSpec(claim_type=case.claim_type, parameters=tuple(sorted(params.items())))
    finding = PreparedFinding(source_intent_id=1, fact_ids=(1,), name=case.id, severity="medium", summary="s",
                              evidence=((_digest(case), "proof"),), endpoint_key=EP + case.path, task_id=1, claim_spec=claim)
    verifier = RuleBasedVerifier(_Reader(case))
    if provider is not None:
        from tempera.verification.semantic import HybridVerifier
        verifier = HybridVerifier(verifier, _Reader(case), provider, usage)
    verdict = verifier.verify(finding)
    return {"id": case.id, "verdict": verdict.verdict.value, "claim_validity": verdict.claim_validity.value,
            "observation": {"name": case.id, "severity": "medium", "endpoint_key": EP + case.path,
                            "evidence_refs": [_digest(case)],
                            "claim": ({"claim_type": case.claim_type,
                                       "parameters": ({"signature": case.signature} if case.signature else {})}
                                      if case.claim_type else None),
                            "verification_state": {"inconclusive": "inconclusive"}.get(verdict.verdict.value,
                                                                                         verdict.verdict.value)}}


def evaluate(cases: list[Case] = CASES, provider=None) -> dict:
    from tempera.verification.semantic import SemanticUsage
    usage = SemanticUsage()
    started = time.perf_counter()
    results = {case.id: run_case(case, provider, usage) for case in cases}
    elapsed = time.perf_counter() - started
    # Duplicate observations of one finding (same group) count once, using the same identity the Console uses.
    observations = [results[case.id]["observation"] for case in cases]
    merged = finding_identity.merge(observations)
    unique = []
    for finding in merged:
        first = cases[finding["observation_indexes"][0]]
        unique.append({"case": first, "state": finding["verification_state"], "members": finding["observation_indexes"]})
    tp = sum(1 for u in unique if u["state"] == "verified" and u["case"].real)
    fp = sum(1 for u in unique if u["state"] == "verified" and not u["case"].real)
    fn = sum(1 for u in unique if u["state"] != "verified" and u["case"].real and u["case"].expected == "verified")
    real = sum(1 for u in unique if u["case"].real)
    verifiable = sum(1 for u in unique if u["case"].real and u["case"].expected == "verified")
    states = Counter(u["state"] for u in unique)
    wrong = [u["case"].id for u in unique if u["state"] != u["case"].expected]
    refuted_real = [u["case"].id for u in unique if u["state"] == "refuted" and u["case"].real]
    # Three recalls over the same ground truth (every real exposure of the target, reported or not).
    truth = real + len(UNDISCOVERED)
    verifiable_total = verifiable          # the undiscovered ones are not counted as verifiable: no rule was ever asked
    validity = Counter(results[u["case"].id]["claim_validity"] for u in unique)
    return {
        "ground_truth_real_exposures": truth,
        "discovery_recall": round(real / truth, 4),                    # real exposures the agent reported at all
        "verification_recall": round(tp / real, 4) if real else None,  # of those reported, how many ended VERIFIED
        "end_to_end_recall": round(tp / truth, 4),                     # of every real exposure, how many ended VERIFIED
        "claim_validity": dict(validity),   # supported / refuted / inconclusive / unsupported, kept apart
        "verification_cost": {"model_calls": usage.calls, "model_tokens": usage.input_tokens + usage.output_tokens,
                              "input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens,
                              "seconds": round(elapsed, 4),
                              "note": "rules only: no model" if provider is None else "hybrid: model asked only after every trust gate held"},
        "per_case": {r["id"]: r["verdict"] for r in results.values()},
        "observations": len(cases), "unique_findings": len(unique), "merged_observations": len(cases) - len(unique),
        "decision_matches_expected": len(unique) - len(wrong), "decision_mismatches": wrong,
        "verified": states["verified"], "refuted": states["refuted"], "inconclusive": states["inconclusive"],
        "mixed": states["mixed"],
        "precision_of_verified": round(tp / (tp + fp), 4) if tp + fp else None,
        "false_verified": fp,
        # recall over what the system can verify at all, and over every real exposure (the honest one)
        "recall_of_verifiable": round(tp / verifiable, 4) if verifiable else None,
        "recall_of_all_real": round(tp / real, 4) if real else None,
        "real_exposures": real, "verified_real": tp, "missed_verifiable": fn,
        "refuted_real_findings": refuted_real,
        "inconclusive_rate": round(states["inconclusive"] / len(unique), 4),
        "unsupported_claims": sorted(c for c, r in results.items() if r["claim_validity"] == "unsupported"),
    }


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=1, ensure_ascii=False))
    sys.exit(0)
