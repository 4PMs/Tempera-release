import pytest

from tempera.agent.methodology import WorkerObservation
from tempera.agent.run_usage import failed_call_record
from tempera.orchestration.coordinator import PlanResult, WorkerResult
from tempera.tools.registry import get_tool_capability, list_tool_capabilities, recommend_tools_for_surface_type


def test_tool_catalog_returns_owned_copies_not_registry_state():
    listed = list_tool_capabilities()
    listed[0].notes.append("caller mutation")
    listed[0].supported_surface_types.clear()

    fresh = get_tool_capability(listed[0].name)
    assert fresh is not None
    assert "caller mutation" not in fresh.notes
    assert fresh.supported_surface_types
    assert all(item is not listed[0] for item in recommend_tools_for_surface_type("root_page"))


def test_worker_and_planner_results_reject_malformed_contracts_at_creation():
    with pytest.raises(ValueError):
        WorkerResult(state="unknown")
    with pytest.raises(ValueError):
        WorkerResult(facts=("",))
    with pytest.raises(ValueError):
        WorkerResult(proofs=((-1, 1),))
    with pytest.raises(TypeError):
        PlanResult(intents=[])
    with pytest.raises(ValueError):
        PlanResult(proofs=((0, 1),))


def test_observation_serialization_detaches_context_and_safe_proof():
    context = {"scope": {"allowed_hosts": ["example.test"]}}
    safe_proof = {"alternative": {"url": "http://example.test/safe"}}
    observation = WorkerObservation(
        observation_id="o1", task_id=1, intent_id=2, tool="scoped_http_get",
        methodology_id="http_surface_observation", methodology_version="1", source="worker",
        outcome="success", observation_status="observed", context=context, safe_proof=safe_proof,
    )
    record = observation.to_dict()
    context["scope"]["allowed_hosts"].append("evil.test")
    safe_proof["alternative"]["url"] = "http://evil.test/"
    assert record["context"]["scope"]["allowed_hosts"] == ["example.test"]
    assert record["safe_proof"]["alternative"]["url"] == "http://example.test/safe"


def test_failed_usage_preserves_provider_identity_without_error_text():
    record = failed_call_record(
        type("Provider", (), {"provider": "deepseek", "model": "m1"})(),
        agent="planner", index=0, attempt=1, duration_sec=0.1,
        error=RuntimeError("secret response body"),
    )
    assert record["provider"] == "deepseek"
    assert "secret response body" not in str(record)
