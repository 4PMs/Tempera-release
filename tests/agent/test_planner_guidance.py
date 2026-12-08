from tempera.agents.strategy.planner import _SYSTEM


def test_assessment_guidance_requires_baseline_variation_and_claim_alignment():
    assert "capture a baseline" in _SYSTEM
    assert "bounded benign input variations" in _SYSTEM
    assert "keep its claim and CWE aligned" in _SYSTEM


def test_command_injection_guidance_requires_observed_execution_evidence():
    assert "report CWE-78 only when" in _SYSTEM
    assert "reached command execution" in _SYSTEM
    assert "unavailable or unobserved response" in _SYSTEM
