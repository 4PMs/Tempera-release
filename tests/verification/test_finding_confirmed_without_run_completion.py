"""A finding is confirmed by its own evidence review, never by the Run having "completed" (ARTEX-style: a budget stop is not a gate)."""
from console.backend.security.findings import run_weaknesses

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


def test_an_errored_run_still_measures_nothing():
    states, _ = _states({"status": "invalid", "assessment": ASSESSMENT})
    assert set(states.values()) == {"unmeasured"}


def test_a_partial_run_without_an_assessment_stays_unmeasured():
    states, _ = _states({"status": "partial"})
    assert set(states.values()) == {"unmeasured"}
