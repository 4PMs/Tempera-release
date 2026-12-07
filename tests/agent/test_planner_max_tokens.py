import json
from types import SimpleNamespace

from tempera.agent.action_boundary import ActionScope
from tempera.agent.provider import PlannerToolCall
from tempera.agents.strategy.planner import AssessmentPlanner


class RecordingModel:
    model = "recording"

    def __init__(self):
        self.max_tokens = []

    def generate(self, *, system_prompt, user_prompt, max_tokens=None, tools=None, **kwargs):
        self.max_tokens.append(max_tokens)
        call = PlannerToolCall(
            name="scoped_http_get",
            arguments=json.dumps({
                "url": "https://t.example:18443/benchmark/x/",
                "purpose": "read the target",
            }),
            call_id="c1",
        )
        return SimpleNamespace(
            provider="test",
            model=self.model,
            content="",
            tool_calls=(call,),
            finish_reason="tool_calls",
            raw_response="{}",
            usage={"prompt_tokens": 1, "completion_tokens": 1},
        )


def test_unbounded_steps_keep_planner_completion_limit():
    model = RecordingModel()
    planner = AssessmentPlanner(
        "https://t.example:18443/benchmark/x/",
        ActionScope(
            allowed_hosts=("t.example",),
            allowed_protocols=("https",),
            allowed_ports=(18443,),
        ),
        evidence=None,
        model=model,
        unbounded_tokens=True,
    )

    planner({
        "goal": "map the target",
        "configured_target": "https://t.example:18443/benchmark/x/",
        "constraints": [],
        "intents": [{"id": 1, "state": "done", "text": "initial observation"}],
        "facts": [],
        "findings": [],
        "goals": [],
        "objectives": [],
        "edges": [],
        "open_goal_ids": [],
        "final": False,
    })

    assert model.max_tokens == [10000]


def test_planner_context_keeps_open_goal_text_in_one_place():
    planner = AssessmentPlanner(
        "https://t.example:18443/benchmark/x/",
        ActionScope(
            allowed_hosts=("t.example",),
            allowed_protocols=("https",),
            allowed_ports=(18443,),
        ),
        evidence=None,
        model=None,
    )
    context = planner._context({
        "goal": "Review the workflow.", "constraints": [], "intents": [], "facts": [], "findings": [],
        "goals": [
            {"id": 1, "state": "open", "text": "Review the workflow."},
            {"id": 2, "state": "met", "text": "Check the landing page."},
        ],
        "objectives": [
            {"objective_id": "o1", "goal_id": 1, "text": "Review the workflow.", "status": "open",
             "gaps": ["workflow"], "asset_scope": [], "evidence_refs": []},
            {"objective_id": "o2", "goal_id": 2, "text": "Check the landing page.", "status": "met",
             "gaps": [], "asset_scope": [], "evidence_refs": []},
        ],
        "edges": [], "open_goal_ids": [1], "final": False,
    })

    assert context["open_goals"] == [{"id": 1, "text": "Review the workflow."}]
    assert "text" not in context["objectives"][0]
    assert context["objectives"][1]["text"] == "Check the landing page."

