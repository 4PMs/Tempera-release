import json

from tempera.intents.completion import judge_completion


def _intent(intent_id="i1", url="http://target.test/metrics"):
    return {
        "id": 1,
        "intent_id": intent_id,
        "text": json.dumps({"kind": "http_get", "url": url, "purpose": "observe"}),
        "required_evidence": ["http_observation"],
    }


def _observation(intent_id="i1", target="http://target.test/metrics", **extra):
    return {
        "observation_id": "obs-1",
        "intent_id": intent_id,
        "tool": "scoped_http_get",
        "target": target,
        "status_code": 200,
        "observation_status": "observed",
        "outcome": "success",
        "evidence_sha256": "a" * 64,
        **extra,
    }


def test_completion_ignores_other_intent_observation():
    result = judge_completion(
        _intent(), [_observation(intent_id="other")],
        worker_done=True, worker_produced_output=True, stored_action=True,
    )
    assert not result.complete
    assert result.reason == "no_observation_for_this_intent"


def test_completion_ignores_same_intent_wrong_endpoint():
    result = judge_completion(
        _intent(), [_observation(target="http://target.test/other")],
        worker_done=True, worker_produced_output=True, stored_action=True,
    )
    assert not result.complete


def test_http_completion_requires_evidence_hash():
    result = judge_completion(
        _intent(), [_observation(evidence_sha256=None)],
        worker_done=True, worker_produced_output=True, stored_action=True,
    )
    assert not result.complete
    assert result.reason == "no_observation_for_this_intent"


def test_gateway_unavailable_does_not_count_as_observed_completion():
    result = judge_completion(
        _intent(), [_observation(
            status_code=502,
            observation_status="unknown",
            outcome="execution_error",
            evidence_sha256=None,
            communication_status="upstream_unavailable",
            response_source="gateway",
        )],
        worker_done=True, worker_produced_output=True, stored_action=True,
    )
    assert not result.complete
    assert result.reason == "no_observation_for_this_intent"
