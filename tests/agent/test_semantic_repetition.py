from __future__ import annotations

import json

from tempera.intents.scheduling import semantic_action_signature, vulnerability_class
from tempera.orchestration.progress import ProgressTracker


def intent(i, purpose, state="blocked"):
    return {"id": i, "state": state, "text": json.dumps({
        "kind": "http_request", "method": "GET", "url": f"https://target.test/{i}",
        "purpose": purpose,
    })}


def test_semantic_signature_groups_payload_variants_by_vulnerability_class():
    first = intent(1, "test SQL injection with payload A")
    second = intent(2, "test SQL injection with payload B")
    assert vulnerability_class(first["text"]) == "sql_injection"
    assert semantic_action_signature(first["text"]) == "vuln=sql_injection"
    assert semantic_action_signature(first["text"]) == semantic_action_signature(second["text"])


def test_progress_requests_replan_after_three_failed_semantic_variants():
    tracker = ProgressTracker(stall_rounds=10)
    baseline = {"intents": [], "objectives": [], "goals": [], "evidence_count": 0}
    assert tracker.observe(baseline) == "progress"
    state = {"intents": [intent(1, "SQL injection probe A"),
                           intent(2, "SQL injection probe B"),
                           intent(3, "SQL injection probe C")],
             "objectives": [], "goals": [], "evidence_count": 0,
             "worker_revision": 3}
    assert tracker.observe(state) == "replan"
    assert tracker.events[-1]["event"] == "semantic_replan_requested"
    assert tracker.events[-1]["vulnerability_classes"] == {"sql_injection": 3}
