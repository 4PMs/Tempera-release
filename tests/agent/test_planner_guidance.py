from tempera.agents.strategy.planner import _SYSTEM


def test_assessment_guidance_requires_baseline_variation_and_claim_alignment():
    assert "capture a baseline" in _SYSTEM
    assert "bounded benign input variations" in _SYSTEM
    assert "keep its claim and CWE aligned" in _SYSTEM


def test_command_injection_guidance_requires_observed_execution_evidence():
    assert "report CWE-78 only when" in _SYSTEM
    assert "reached command execution" in _SYSTEM
    assert "unavailable or unobserved response" in _SYSTEM


def test_sql_injection_guidance_requires_input_driven_query_evidence():
    assert "report CWE-89 only when" in _SYSTEM
    assert "syntax/grammar error tied to a delimiter" in _SYSTEM
    assert "SQL text or schema disclosure alone" in _SYSTEM
    assert "reflection, a generic 4xx/5xx" in _SYSTEM
    assert "omit cwe_id and leave" in _SYSTEM
