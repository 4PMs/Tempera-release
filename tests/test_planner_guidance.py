from tempera.agents.strategy.planner import _SYSTEM


def test_assessment_guidance_requires_baseline_variation_and_claim_alignment():
    assert "capture a baseline" in _SYSTEM
    assert "bounded benign input variations" in _SYSTEM
    assert "keep its claim and CWE aligned" in _SYSTEM
