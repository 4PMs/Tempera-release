"""Report state integrity: an automatic acceptance is never shown as a person's approval or independent verification, a finished
assessment without a finding is never read as "weakness reached", and one agent finding is one report row.

Derived from the stored 44-case OWASP run (tests/artifacts/external-owasp-benchmarkjava-20261203/raw-p6)."""
import json
from pathlib import Path

import pytest

from console.backend.reporting import customer_report as cr
from console.backend.runs import verification as ver
from console.contracts.models import RunSummary

FACT = (cr.EvidenceFact("agent:1", "2026-12-03", "기록된 HTTP 응답 상태는 200입니다."),)
AGENT = {"title": "Reflected XSS", "cwe_id": "CWE-79", "evidence_refs": ["agent:1"]}
OK_ASSESSMENT = {"conclusion": "finding_confirmed", "review_status": "accepted", "reviewed_by": "ai-auto"}


def _row(review, state, assessment=OK_ASSESSMENT, evidence=FACT):
    weakness = {"state": state, **({"review": review} if review else {})}
    return cr._finding("V-1", {}, AGENT, False, evidence, assessment, weakness, legacy=False)


def test_ai_auto_acceptance_is_labelled_not_presented_as_human_approval():
    row = _row({"status": "accepted", "reviewed_by": "ai-auto", "reviewed_at": "2026-12-03T12:00:00+00:00"}, "confirmed")
    assert row.state == cr.CONFIRMED                      # approval policy unchanged
    assert "AI 자동" in row.state_reason and "아님" in row.state_reason


def test_human_acceptance_keeps_the_plain_label():
    row = _row({"status": "accepted", "reviewed_by": "alice", "reviewed_at": "2026-12-03T12:00:00+00:00"}, "confirmed",
               assessment={**OK_ASSESSMENT, "reviewed_by": "alice"})
    assert row.state == cr.CONFIRMED and "AI" not in row.state_reason


def test_ai_rejection_is_stated_and_never_confirmed():
    row = _row({"status": "rejected", "reviewed_by": "ai-auto", "note": "reflection of own input"}, "rejected", evidence=())
    assert row.state == cr.PENDING and "기각" in row.state_reason and "reflection of own input" in row.state_reason


@pytest.mark.parametrize("state", ["unmeasured", "candidate"])
def test_accepted_review_on_an_unfinished_or_unaccepted_run_is_not_confirmed(state):
    row = _row({"status": "accepted", "reviewed_by": "ai-auto"}, state)
    assert row.state == cr.PENDING and "확인 처리하지 않았습니다" in row.state_reason


def test_no_review_stays_pending():
    assert _row(None, "candidate").state == cr.PENDING


def _doc(title="Reflected XSS", refs=("agent:1",), assets=()):
    return {"id": "abc123", "title": title, "evidence_refs": list(refs), "affected_components": list(assets),
            "cwe": {"id": "CWE-79"}, "proof": {"state": "confirmed"}}


def test_saved_report_pairs_a_seeded_row_with_its_agent_finding_once():
    pairs = list(cr._merge_findings([_doc()], [AGENT], saved=True))
    assert len(pairs) == 1 and pairs[0][0] and pairs[0][1] and pairs[0][2] is False


def test_pairing_still_refuses_different_title_refs_or_non_unique_match():
    assert len(list(cr._merge_findings([_doc(title="Other")], [AGENT], saved=True))) == 2
    assert len(list(cr._merge_findings([_doc(refs=("agent:9",))], [AGENT], saved=True))) == 2
    twin = dict(AGENT)
    rows = list(cr._merge_findings([_doc()], [AGENT, twin], saved=True))
    assert all(not (d and a) for d, a, _ in rows)          # two candidates: no silent pairing


def _summary(**kw):
    return RunSummary(run_id="r", status="completed", **kw)


def test_finished_assessment_without_finding_is_not_a_reached_weakness():
    done = _summary(run_profile="assessment", goal_success=True)
    assert ver.baseline_reached(done) is False
    assert ver.retest_reached(done) is None               # says nothing either way
    legacy = _summary(run_profile="benchmark", goal_success=True)
    assert ver.baseline_reached(legacy) is True and ver.retest_reached(legacy) is True


def test_remediation_is_never_verified_from_an_assessment_without_findings():
    remediation = {"remediation_id": "x", "baseline_run_id": "b", "scope": "target_fix", "kind": "target_fix", "techniques": []}
    base = (_summary(run_profile="assessment", goal_success=True), {}, [])
    retest = (_summary(run_profile="assessment", goal_success=False), {}, [])
    result = ver.verify(remediation, base, retest, scopes={"target_fix"})
    assert result["status"] == "inconclusive"
    assert result["goal"]["baseline_reached"] is False       # a finished assessment is not a reached weakness


STORED = Path(__file__).resolve().parents[1] / "artifacts" / "external-owasp-benchmarkjava-20261203" / "raw-p6"


@pytest.mark.skipif(not STORED.is_dir(), reason="stored p6 records not present")
@pytest.mark.parametrize("test", ["00618", "00679", "01030", "02037", "02086", "00724", "01616"])
def test_stored_runs_give_one_row_per_agent_finding_and_none_confirmed_without_evidence(test):
    payload = json.loads((STORED / f"BenchmarkTest{test}" / "report.json").read_text(encoding="utf-8"))
    report = cr.build(payload)
    assert len(report.findings) == len(payload["customer_sources"]["run"]["assessment"]["findings"])
    assert all(item.state != cr.CONFIRMED for item in report.findings)   # no sealed evidence here: never "확인 완료"


def test_proof_facts_need_the_runs_own_sealed_evidence_not_an_empty_default():
    """`/api/runs/{id}/report/export.docx` must hand `build()` the Run's own result.json as `sealed`: without it,
    `_proof_facts` can never resolve a binding and every finding reads "증빙 미확인" even when the Gateway
    independently captured the exact response the finding cites (app.py's `word()` endpoint)."""
    from console.backend.runs.proof import canonical_sha256

    gateway = {"status": "finalized"}
    agent_events = [{"seq": 25, "status_code": 200, "timestamp": "2026-12-11T06:52:01+00:00"}]
    assessment = {"conclusion": "finding_confirmed", "evidence_refs": ["agent:25"]}
    bundle = {
        "schema": "tempera.proof-bundle.v2", "complete": True,
        "sha256": canonical_sha256({"gateway": gateway, "browser": [], "agent": agent_events}),
        "bindings": [{"ref": "agent:25", "status": "resolved", "sha256": canonical_sha256(agent_events[0])}],
    }
    sealed = {"evidence": gateway, "agent_events": agent_events, "assessment": assessment}

    assert not cr._proof_facts({**assessment, "proof_bundle": bundle}, {})          # the old, unwired call: always empty
    facts = cr._proof_facts({**assessment, "proof_bundle": bundle}, sealed)         # the fixed call: resolves the cited event
    assert set(facts) == {"agent:25"}
    assert "200" in facts["agent:25"].summary
