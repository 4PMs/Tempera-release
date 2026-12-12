"""Contracts for browser calls that must stay backed by Console routes."""

import json

from fastapi.testclient import TestClient


def test_legacy_benchmark_runtime_is_accepted_as_the_current_runtime():
    from console.contracts.models import RunConfig

    config = RunConfig(model="deepseek-chat", target_url="http://127.0.0.1:9", agent_runtime="benchmark")
    assert config.agent_runtime == "tempera_agent"


def test_scenario_draft_round_trip_and_run_preset_routes(monkeypatch, tmp_path):
    monkeypatch.setenv("TEMPERA_STATE", str(tmp_path / "state"))
    monkeypatch.setenv("TEMPERA_KEYS", str(tmp_path / "keys"))
    monkeypatch.setenv("TEMPERA_INPUT", str(tmp_path / "input"))
    monkeypatch.setenv("TEMPERA_CONTROL_GATE", "off")

    # Import after the isolated state paths are configured: app.py creates its store at import time.
    import importlib, sys
    loaded = sys.modules.get("console.backend.app")
    module = importlib.reload(loaded) if loaded else importlib.import_module("console.backend.app")
    app = module.app

    with TestClient(app, raise_server_exceptions=False) as client:
        payload = {"environment_id": "shared", "document": {"title": "Draft", "steps": [{"id": "step-1", "tool": "http"}]}}
        saved = client.put("/api/scenario-drafts/draft-1", json=payload)
        assert saved.status_code == 200
        assert saved.json()["document"] == payload["document"]
        assert client.get("/api/scenario-drafts/draft-1").json()["id"] == "draft-1"
        assert client.post("/api/scenario-drafts/draft-1/publish").status_code == 200
        assert any(item["id"] == "draft-1" for item in client.get("/api/meta/scenarios").json())

        assert client.put("/api/run-presets/default", json={"model": "test"}).status_code == 200
        assert client.get("/api/run-presets").json()["presets"][0]["name"] == "default"
        assert client.delete("/api/run-presets/default").status_code == 204


def test_run_graph_route_returns_persisted_attack_and_asset_graph(monkeypatch, tmp_path):
    monkeypatch.setenv("TEMPERA_STATE", str(tmp_path / "state"))
    monkeypatch.setenv("TEMPERA_KEYS", str(tmp_path / "keys"))
    monkeypatch.setenv("TEMPERA_INPUT", str(tmp_path / "input"))
    monkeypatch.setenv("TEMPERA_CONTROL_GATE", "off")

    import importlib, sys
    loaded = sys.modules.get("console.backend.app")
    module = importlib.reload(loaded) if loaded else importlib.import_module("console.backend.app")
    run_dir = module.RUNS / "graph-run"
    run_dir.mkdir(parents=True)
    (run_dir / "result.json").write_text(json.dumps({
        "knowledge_graph": {
            "nodes": [{"id": "asset:1", "kind": "asset"}],
            "edges": [],
        },
        "attack_chain": [{"intent_id": "intent-1"}],
        "assets": [{"id": "1", "asset_key": "example.test"}],
        "facts": ["endpoint observed"],
        "findings": [],
        "intents": [{"id": "intent-1"}],
    }), encoding="utf-8")

    with TestClient(module.app, raise_server_exceptions=False) as client:
        response = client.get("/api/runs/graph-run/graph")

    assert response.status_code == 200
    payload = response.json()
    assert payload["knowledge_graph"]["nodes"][0]["id"] == "asset:1"
    assert payload["attack_chain"][0]["intent_id"] == "intent-1"
    assert payload["assets"][0]["asset_key"] == "example.test"
