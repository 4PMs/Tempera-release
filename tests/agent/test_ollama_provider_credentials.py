"""Ollama credentials: one provider, two servers.

Ollama and Ollama Cloud speak the same native API (`POST {base}/api/chat`); the base URL
picks the server and only Cloud needs a key. These tests pin the properties that make that
work: the operator's key (the same UI-entered value DeepSeek uses) wins over the
environment, and a keyless run sends no Authorization header instead of refusing to build
the provider.
"""
from __future__ import annotations

import pytest

import tempera.agent.provider as provider_module
from tempera.agent.provider import OllamaProvider, build_planner_provider


def _capture_request(monkeypatch):
    captured: dict[str, object] = {}

    def fake_post(url, *, control=None, headers=None, json=None, timeout=None):
        captured["url"] = url
        captured["headers"] = headers
        raise RuntimeError("stop-before-network")

    monkeypatch.setattr(provider_module, "_cancellable_post", fake_post)
    return captured


def test_constructor_key_wins_over_env(monkeypatch):
    monkeypatch.setenv("OLLAMA_API_KEY", "env-key")

    provider = OllamaProvider(model="glm-5.3", base_url="https://ollama.com", api_key="ui-key")

    assert provider.api_key == "ui-key"
    assert provider.base_url == "https://ollama.com"
    assert provider.model == "glm-5.3"


def test_constructor_key_works_without_any_env(monkeypatch):
    monkeypatch.delenv("OLLAMA_API_KEY", raising=False)

    assert OllamaProvider(api_key="ui-key").api_key == "ui-key"


def test_env_is_still_the_fallback(monkeypatch):
    monkeypatch.setenv("OLLAMA_API_KEY", "env-key")

    assert OllamaProvider().api_key == "env-key"


def test_blank_constructor_key_falls_back_to_env(monkeypatch):
    monkeypatch.setenv("OLLAMA_API_KEY", "env-key")

    assert OllamaProvider(api_key="   ").api_key == "env-key"


def test_no_key_anywhere_still_builds_the_provider(monkeypatch):
    """A local Ollama authenticates nobody, so a missing key is not an error."""
    monkeypatch.delenv("OLLAMA_API_KEY", raising=False)

    assert OllamaProvider(model="llama3").api_key == ""


def test_no_key_sends_no_authorization_header(monkeypatch):
    monkeypatch.delenv("OLLAMA_API_KEY", raising=False)
    captured = _capture_request(monkeypatch)
    provider = OllamaProvider(model="llama3", base_url="http://127.0.0.1:11434")

    with pytest.raises(RuntimeError, match="stop-before-network"):
        provider.generate(system_prompt="s", user_prompt="u")

    assert captured["url"] == "http://127.0.0.1:11434/api/chat"
    assert "Authorization" not in captured["headers"]


def test_key_becomes_a_bearer_header(monkeypatch):
    monkeypatch.delenv("OLLAMA_API_KEY", raising=False)
    captured = _capture_request(monkeypatch)
    provider = OllamaProvider(model="glm-5.3", base_url="https://ollama.com", api_key="ui-key")

    with pytest.raises(RuntimeError, match="stop-before-network"):
        provider.generate(system_prompt="s", user_prompt="u")

    assert captured["headers"]["Authorization"] == "Bearer ui-key"


def test_openai_compatible_v1_suffix_is_dropped():
    # The Console's Ollama preset used to carry /v1, but this provider posts to {base}/api/chat.
    provider = OllamaProvider(model="glm-5.3", base_url="http://127.0.0.1:11434/v1", api_key="k")

    assert provider.base_url == "http://127.0.0.1:11434"


def test_builder_passes_the_ui_key_through(monkeypatch):
    monkeypatch.delenv("OLLAMA_API_KEY", raising=False)

    provider = build_planner_provider(
        "ollama", model="glm-5.3", api_key="ui-key", base_url="https://ollama.com"
    )

    assert isinstance(provider, OllamaProvider)
    assert provider.api_key == "ui-key"
