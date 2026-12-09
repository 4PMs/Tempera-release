"""A quick-Run draft reserved with nothing chosen takes its target from the link in the first message."""

import importlib
import sys

from fastapi.testclient import TestClient

BODY = {"target_mode": "managed", "run_profile": "assessment", "approval_mode": "auto", "planner_mode": "single",
        "autonomous_unbounded": True, "parallel_workers": 4}


def console(monkeypatch, tmp_path):
    for key in ("STATE", "KEYS", "INPUT"):
        monkeypatch.setenv(f"TEMPERA_{key}", str(tmp_path / key.lower()))
    monkeypatch.setenv("TEMPERA_CONTROL_GATE", "off")
    loaded = sys.modules.get("console.backend.app")
    module = importlib.reload(loaded) if loaded else importlib.import_module("console.backend.app")
    return module, TestClient(module.app, base_url="http://localhost")


def test_link_in_first_message_becomes_the_environment_and_target(monkeypatch, tmp_path):
    module, client = console(monkeypatch, tmp_path)
    run_id = client.post("/api/runs/draft", json=BODY).json()["run_id"]
    assert client.get("/api/environments").json() == []
    # No link: still asked for.
    assert "대상 주소" in client.post(f"/api/runs/{run_id}/prompts", json={"content": "스캔해줘"}).json()["detail"]
    # With a link but no model: the environment exists, the model is what is still missing.
    reply = client.post(f"/api/runs/{run_id}/prompts", json={"content": "http://192.168.0.10:3000 점검해줘"})
    assert reply.status_code == 409 and "모델" in reply.json()["detail"] and "대상 주소" not in reply.json()["detail"]
    environments = client.get("/api/environments").json()
    assert [env["base_url"] for env in environments] == ["http://192.168.0.10:3000"]
    config = module.directory(run_id) / "config.json"
    assert "draft_missing" in config.read_text(encoding="utf-8")
    # A second draft naming the same link reuses the environment.
    second = client.post("/api/runs/draft", json=BODY).json()["run_id"]
    client.post(f"/api/runs/{second}/prompts", json={"content": "http://192.168.0.10:3000"})
    assert len(client.get("/api/environments").json()) == 1


def test_saved_model_and_link_leave_nothing_missing(monkeypatch, tmp_path):
    module, client = console(monkeypatch, tmp_path)
    saved = client.post("/api/llm-providers", json={"provider": "deepseek", "model": "deepseek-chat", "base_url": "https://api.deepseek.com", "api_key": "sk-test-key-123456"})
    assert saved.status_code == 201, saved.text
    run_id = client.post("/api/runs/draft", json=BODY).json()["run_id"]
    module._complete_draft_from_message(module.orchestrator, run_id, "https://example.test/app 를 탐색해줘")
    public = (module.directory(run_id) / "config.json").read_text(encoding="utf-8")
    assert "draft_missing" not in public and "example.test" in public
