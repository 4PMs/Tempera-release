"""Without this, the Planner's kali_tool function spec tells the model to use the one approved
container_id, but never shows it the actual value anywhere in context -- so it guesses a
plausible-looking name ("kali", "target-kali", ...) instead, which the (correctly strict)
dispatch-side check then refuses every single time. This is exactly what a live Run against
the real stack hit: see the kali_tool live-wiring commit for the captured model output."""
from tempera.agent.action_boundary import ActionScope
from tempera.agents.strategy.planner import AssessmentPlanner

_BASE_STATE = {
    "goal": "Review the workflow.", "constraints": [], "findings": [], "goals": [],
    "objectives": [], "open_goal_ids": [], "edges": [], "final": False,
    "facts": [], "intents": [],
}


def test_allowed_container_ids_are_shown_in_the_scope_context():
    planner = AssessmentPlanner(
        "http://target:9090/",
        ActionScope(allowed_hosts=("target",), allowed_protocols=("http",), allowed_ports=(9090,),
                   allowed_container_ids=("cve-2023-37999-agent-1",)),
        evidence=None, model=None,
    )
    context = planner._context(dict(_BASE_STATE))
    assert context["scope"]["allowed_container_ids"] == ["cve-2023-37999-agent-1"]


def test_the_key_is_absent_entirely_for_an_ordinary_http_only_run():
    planner = AssessmentPlanner(
        "http://target:9090/",
        ActionScope(allowed_hosts=("target",), allowed_protocols=("http",), allowed_ports=(9090,)),
        evidence=None, model=None,
    )
    context = planner._context(dict(_BASE_STATE))
    assert "allowed_container_ids" not in context["scope"]
