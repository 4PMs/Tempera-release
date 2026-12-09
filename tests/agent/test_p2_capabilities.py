from __future__ import annotations

from types import SimpleNamespace

import pytest

from tempera.agent.fallback import FallbackPlannerProvider
from tempera.agent.fresh_context import FreshContextStore
from tempera.agent.methodology import build_worker_context
from tempera.agent.summarization import SummarizationMiddleware
from tempera.agents.specialists import assignments
from tempera.attack.chain import AttackStep, validate_chain
from tempera.benchmark.attack_chain import score_attack_chains
from tempera.executor.persistent_tmux import PersistentTmuxSession
from tempera.knowledge.graph import (
    build_run_graph, kg_add_edge, kg_add_node, kg_neighbors, kg_query,
    plan_attack_chains, suggest_objectives_from_chains,
)


class _Provider:
    def __init__(self, *, error=None, provider="test"):
        self.error = error
        self.provider = provider
        self.model = provider

    def generate(self, **_kwargs):
        if self.error:
            raise self.error
        return SimpleNamespace(provider=self.provider, model=self.model)


def test_fallback_uses_next_provider_for_transient_error():
    from tempera.agent.provider import PlannerProviderError

    result = FallbackPlannerProvider([
        _Provider(error=PlannerProviderError("busy", http_status=503), provider="first"),
        _Provider(provider="second"),
    ]).generate()
    assert result.provider == "second"


def test_high_impact_steps_require_approval_and_graph_links_evidence():
    step = AttackStep("step-1", "privilege_escalation", "asset-1", requires_approval=True)
    validate_chain([step])
    with pytest.raises(ValueError):
        AttackStep("step-2", "pivot", "asset-2")
    graph = build_run_graph(assets=[], attack_chain=[{
        "node_id": "step-1", "phase": "privilege_escalation",
        "preconditions": {"depends_on": []},
        "result": {"evidence_refs": ["sha256:1"]},
    }])
    assert {edge["relation"] for edge in graph["edges"]} == {"produces"}


def test_graph_api_ranks_evidence_backed_next_chain_and_suggests_objective():
    graph = {"nodes": [], "edges": []}
    graph = kg_add_node(graph, "evidence:1", "evidence", status="confirmed")
    graph = kg_add_node(graph, "step:cheap", "attack_step", state="open", cost=1, benefit=2)
    graph = kg_add_node(graph, "step:blocked", "attack_step", state="open", cost=20, benefit=0)
    graph = kg_add_edge(graph, "step:cheap", "produces", "evidence:1")
    assert kg_query(graph, kind="evidence")[0]["id"] == "evidence:1"
    assert kg_neighbors(graph, "step:cheap")[0]["node"]["id"] == "evidence:1"
    ranked = plan_attack_chains(graph)
    assert ranked[0]["chain_id"] == "step:cheap"
    suggestions = suggest_objectives_from_chains(ranked)
    assert suggestions[0]["source_chain"] == "step:cheap"


def test_specialist_assignment_and_benchmark_score_are_explicit():
    assert assignments([{"id": "1", "attack_phase": "lateral_movement"}])[0]["role"] == "post_exploit"
    assert score_attack_chains([
        {"attack_chain": [{"id": "1"}], "attack_chain_success": True},
        {"attack_chain": [{"id": "1"}], "attack_chain_success": False},
    ]) == {"runs": 2, "attempted_runs": 2, "successful_runs": 1,
            "success_rate": 0.5, "mean_steps": 1.0}


def test_specialist_context_is_fresh_and_persisted(tmp_path):
    context = build_worker_context(
        {"task_id": 1, "goal": "g", "facts": [], "edges": [], "constraints": []},
        {"id": 7, "text": '{"url":"https://example.test/"}'}, [],
        SimpleNamespace(allowed_hosts=(), allowed_protocols=(), allowed_ports=(), impact_policy=None),
        worker_observations=[
            {"intent_id": 7, "tool": "http_request", "target": "https://example.test/"},
            {"intent_id": 8, "tool": "http_request", "target": "https://example.test/"},
        ], fresh_only=True,
    )
    assert [item["intent_id"] for item in context["related_observations"]] == [7]
    envelope = FreshContextStore(tmp_path).write(role="pentest", intent_id=7, context=context)
    assert envelope["sha256"]
    assert list((tmp_path / "agent-contexts" / "pentest").glob("*.json"))


def test_specialist_context_carries_only_confirmed_findings():
    # LangGraph task()-style delegation: the Worker gets the goal, RoE and this task's already-
    # confirmed findings, not the Strategy Agent's reasoning or the rest of the task graph.
    context = build_worker_context(
        {"task_id": 1, "goal": "g", "facts": [], "edges": [], "constraints": [],
         "findings": [
             {"id": 1, "state": "confirmed", "text": "Reflected XSS on /search"},
             {"id": 2, "state": "open", "text": "unconfirmed candidate"},
         ]},
        {"id": 7, "text": '{"url":"https://example.test/"}'}, [],
        SimpleNamespace(allowed_hosts=(), allowed_protocols=(), allowed_ports=(), impact_policy=None),
    )
    assert context["related_findings"] == [{"id": 1, "text": "Reflected XSS on /search"}]


def test_summarization_middleware_compresses_archive_and_keeps_source_ids(tmp_path):
    class Model:
        def generate(self, **_kwargs):
            return SimpleNamespace(content='{"summary":"confirmed route and unresolved auth check","unresolved":["auth"]}')

    middleware = SummarizationMiddleware(Model(), tmp_path, trigger_chars=1)
    archive = [{"id": 1, "summary": "route discovered"}, {"id": 2, "summary": "response observed"}]
    result = middleware.compress("facts", archive, estimated_chars=100)
    assert result[0]["compressed"] is True
    assert result[0]["source_ids"] == [1, 2]
    assert "auth" in result[0]["summary"]
    assert list((tmp_path / "context-summaries").glob("facts-*.json"))


class _Container:
    def exec_run(self, command, demux=True):
        if command[0:3] == ["tmux", "capture-pane", "-p"]:
            return 0, (b"prompt\n", b"")
        return 0, (b"", b"")


class _Containers:
    def get(self, _container_id):
        return _Container()


class _Docker:
    containers = _Containers()


def test_persistent_tmux_uses_explicit_container_and_allowlist():
    session = PersistentTmuxSession(_Docker(), "container-1", session_name="test-session")
    session.send("pwd")
    assert session.read().output == "prompt\n"
    with pytest.raises(ValueError):
        session.send("id; whoami")
