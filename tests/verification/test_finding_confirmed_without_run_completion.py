"""A finding is confirmed by its own evidence review, never by the Run having "completed" (ARTEX-style: a budget stop is not a gate)."""
from console.backend.security.findings import derive, run_weaknesses

ASSESSMENT = {"conclusion": "finding_confirmed", "review_status": "accepted", "reviewed_by": "ai-auto"}
CWES = [{"id": "CWE-89", "name": "SQL injection", "reported": True}, {"id": "CWE-306", "name": "Missing auth", "reported": True}]
REVIEWS = {"CWE-89": {"status": "accepted"}, "CWE-306": {"status": "rejected"}}


def _states(summary):
    result = run_weaknesses(summary, CWES, [], {}, None, REVIEWS)
    return {item["id"]: item["state"] for item in result["weaknesses"]}, result["state"]


def test_a_run_that_ended_early_still_confirms_its_reviewed_findings():
    states, overall = _states({"status": "partial", "assessment": ASSESSMENT})
    assert states == {"CWE-89": "confirmed", "CWE-306": "rejected"}
    assert overall == "confirmed"


def test_a_run_that_exhausted_its_token_budget_still_confirms_its_reviewed_findings():
    # The real shape a budget-exhausted assessment Run takes: `status` "partial" *and* a non-empty `error` string
    # (the termination reason, not a crash). Regression for the case the first test above did not actually cover,
    # since it never set `error` and so never exercised the overly broad `bool(summary.get("error"))` gate.
    states, overall = _states({"status": "partial", "error": "run token budget exhausted", "assessment": ASSESSMENT})
    assert states == {"CWE-89": "confirmed", "CWE-306": "rejected"}
    assert overall == "confirmed"


def test_an_errored_run_still_measures_nothing():
    states, _ = _states({"status": "invalid", "assessment": ASSESSMENT})
    assert set(states.values()) == {"unmeasured"}


def test_a_partial_run_without_an_assessment_stays_unmeasured():
    states, _ = _states({"status": "partial"})
    assert set(states.values()) == {"unmeasured"}


def test_an_errored_non_assessment_run_with_a_stray_error_string_stays_unmeasured():
    # A legacy/benchmark Run (no assessment of its own) with any `error` string still has no vetted answer.
    states, _ = _states({"status": "completed", "error": "something went wrong", "goal_success": True})
    assert set(states.values()) == {"unmeasured"}


def test_the_environment_dashboard_counts_a_budget_exhausted_runs_confirmed_finding_as_reached():
    # This is what feeds the Overview page's "확인된 취약점"/"도달률" cards: a Run that ended on a token budget, not
    # a crash, with an accepted confirmed finding, must count — not read as if nothing was ever measured. `goal_success`
    # is set to the real shape the agent runtime leaves it in on an assessment Run that reported findings: an explicit
    # `False` (a leftover CTF-style "did the stated goal succeed" flag, unrelated to the assessment's own verdict), not
    # merely absent — a plain None-check would miss this and let the stale flag silently override the real one.
    run = {
        "run_id": "r1", "started_at": "2026-12-10T09:00:00+00:00", "status": "partial",
        "error": "run token budget exhausted", "scenario": None, "goal_success": False,
        "assessment": ASSESSMENT,
        "finding_cwes": [{"id": "CWE-89", "name": "SQL injection"}],
        "weakness_reviews": {"CWE-89": {"status": "accepted"}},
    }
    result = derive([run], {}, None)
    assert result["overall"]["before"] == {"reached": 1, "evaluated": 1}
    cwe89 = next(item for item in result["findings"] if item["id"] == "CWE-89")
    assert cwe89["before"] == {"reached": 1, "evaluated": 1}
    assert cwe89["status"] == "open"
