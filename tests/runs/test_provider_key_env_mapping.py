"""Every planner provider the Agent supports must reach a key the Console can supply.

The Console launches the Agent as a subprocess and passes the operator's key through an
env var. That mapping used to cover only deepseek and openai, silently writing every other
provider's key into OPENAI_API_KEY, so an Ollama planner started without a usable
credential no matter what the operator typed into the Console.
"""
from __future__ import annotations

from console.backend.runs.local_orchestrator import PROVIDER_KEY_ENV
from tempera.agent.provider import SUPPORTED_PROVIDERS


def test_every_supported_provider_has_a_credential_variable():
    assert set(PROVIDER_KEY_ENV) == set(SUPPORTED_PROVIDERS)


def test_ollama_is_not_routed_through_the_openai_variable():
    assert PROVIDER_KEY_ENV["ollama"] == "OLLAMA_API_KEY"


def test_credential_variables_are_distinct():
    assert len(set(PROVIDER_KEY_ENV.values())) == len(PROVIDER_KEY_ENV)
