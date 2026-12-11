"""Gemini is available in both registration and Run provider presets."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_gemini_is_available_in_registration_menu():
    source = (ROOT / "console/frontend-src/src/components/llm/LlmPage.tsx").read_text(encoding="utf-8")
    providers = source.split("const PROVIDERS:", 1)[1].split("];", 1)[0]
    hints = source.split("const BASE_HINTS:", 1)[1].split("};", 1)[0]
    assert "gemini" in providers.lower()
    assert "generativelanguage.googleapis.com/v1beta/openai" in hints


def test_gemini_is_available_in_run_provider_presets():
    source = (ROOT / "console/frontend-src/src/components/run-start/modelProviderPresets.ts").read_text(encoding="utf-8")
    assert 'id: "gemini"' in source
