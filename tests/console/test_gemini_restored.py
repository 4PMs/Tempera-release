"""Offline saved Gemini credentials through real launch and provider transport."""
from types import SimpleNamespace
import pytest
import requests
from tests.console.test_draft_target_from_message import console
from console.backend.runs import local_orchestrator as runtime
from tempera.agent import provider as providers

@pytest.mark.parametrize("selected", ["gemini", "openai"])
@pytest.mark.parametrize("configured_base", [None, "https://gemini.invalid/v1beta/openai"])
def test_saved_key_reaches_transport(monkeypatch, tmp_path, selected, configured_base):
    module, client = console(monkeypatch, tmp_path)
    key = "synthetic-gemini-offline-only"
    base = configured_base or "https://generativelanguage.googleapis.com/v1beta/openai"
    body = {"provider": "gemini", "model": "gemini-synthetic", "api_key": key, "base_url": configured_base}
    saved = client.post("/api/llm-providers", json=body)
    assert saved.status_code == 201, saved.text
    assert key not in saved.text
    identity = saved.json()["id"]
    assert client.put(f"/api/llm-providers/{identity}", json=body).status_code == 200
    assert client.post(f"/api/llm-providers/{identity}/activate").status_code == 200
    assert any(p["provider"] == "gemini" for p in client.get("/api/llm-providers").json())
    assert any(p["id"] == body["model"] for p in client.get("/api/meta/models").json())
    assert module._usable_model() == (body["model"], "gemini")
    payload = module._prepare_run_payload(module.RunConfig(provider=selected, model=body["model"], target_url="http://127.0.0.1:9"))
    assert payload["provider_api_key"] == key
    root = tmp_path / "offline-launch"
    root.mkdir()
    runner = runtime.LocalOrchestrator(tmp_path / "runs-offline", tmp_path / "keys-offline")
    built, launch_key = runner._build_config(root, payload)
    config = built["_config"]
    assert launch_key == key
    runner._write(root / "agent-config.json", config)
    assert config["planner"].get("base_url") == configured_base
    assert config["approval"]["judge"]["api_key_env"] == "GEMINI_API_KEY"
    assert config["approval"]["judge"]["base_url"] == base
    assert key not in (root / "agent-config.json").read_text(encoding="utf-8")
    captured = {}
    monkeypatch.setattr(runner, "_ensure_gateway_session", lambda *args: None)
    monkeypatch.setattr(runtime.threading.Thread, "start", lambda self: None)
    monkeypatch.setattr(runtime.subprocess, "Popen", lambda *a, **kw: captured.update(kw) or SimpleNamespace(pid=123))
    for name in ("GEMINI_API_KEY", "OPENAI_API_KEY", "DEEPSEEK_API_KEY", "OLLAMA_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(providers, "load_dotenv", lambda: None)
    runner._launch("offline-only", root, provider_key=payload["provider_api_key"])
    env = captured["env"]
    assert env["GEMINI_API_KEY"] == key
    assert not any(name in env for name in ("OPENAI_API_KEY", "DEEPSEEK_API_KEY", "OLLAMA_API_KEY"))
    monkeypatch.setenv("GEMINI_API_KEY", env["GEMINI_API_KEY"])
    outgoing = {}
    def post(url, **kwargs):
        outgoing.update(url=url, **kwargs)
        response = requests.Response()
        response.status_code = 200
        response._content = b'{"choices":[{"message":{"content":"{}"},"finish_reason":"stop"}]}'
        return response
    monkeypatch.setattr(providers.requests, "post", post)
    chain = providers.build_planner_provider_chain(config["planner"])
    assert chain.generate(system_prompt="offline", user_prompt="offline").provider == "gemini"
    assert outgoing["url"] == base + "/chat/completions"
    assert outgoing["headers"]["Authorization"] == "Bearer " + key
    assert outgoing["json"]["model"] == body["model"]


def test_probe_and_legacy_registration(monkeypatch, tmp_path):
    import httpx
    module, client = console(monkeypatch, tmp_path)
    body = {"provider": "gemini", "model": "gemini-offline", "base_url": "https://gemini.invalid/v1beta/openai", "api_key": "synthetic-probe-only"}
    captured = {}
    class OfflineClient:
        def __init__(self, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def get(self, url, **kwargs):
            captured.update(url=url, **kwargs)
            return httpx.Response(200, json={"data": []}, request=httpx.Request("GET", url))
    monkeypatch.setattr(module.httpx, "AsyncClient", OfflineClient)
    result = client.post("/api/llm-providers/test", json=body)
    assert result.status_code == 200, result.text
    assert captured["url"] == body["base_url"] + "/models"
    assert captured["headers"]["Authorization"] == "Bearer synthetic-probe-only"
    assert client.put("/api/product/provider", json={**body, "endpoint": body["base_url"]}).status_code == 200
