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


def test_planner_context_compacts_identical_http_observations_but_keeps_sources():
    planner = AssessmentPlanner(
        "https://t.example:18443/benchmark/x/",
        ActionScope(
            allowed_hosts=("t.example",),
            allowed_protocols=("https",),
            allowed_ports=(18443,),
        ),
        evidence=type("Evidence", (), {"read": lambda _self, _digest: b""})(),
        model=None,
    )
    digest = "a" * 64
    text = f"Observed GET https://t.example:18443/verify?probe=x returned HTTP 400; filtered evidence sha256={digest}"
    context = planner._context({
        "goal": "Review the workflow.", "constraints": [], "intents": [], "findings": [],
        "goals": [], "objectives": [], "open_goal_ids": [], "final": False,
        "facts": [
            {"id": 10, "state": "confirmed", "text": text},
            {"id": 11, "state": "confirmed", "text": text.replace("probe=x", "probe=y")},
        ],
        "edges": [
            {"relation": "yields", "source": 3, "target": 10},
            {"relation": "yields", "source": 5, "target": 11},
        ],
    })

    assert context["context_limits"] == {"facts_in_context": 1, "facts_archived": 0,
                                          "facts_total": 2, "intents_in_context": 0,
                                          "intents_archived": 0, "intents_total": 0,
                                          "facts_summarized_in_closed_phases": 0,
                                          "intents_summarized_in_closed_phases": 0,
                                          "closed_phases": 0}
    assert context["facts"][0]["duplicate_count"] == 2
    assert context["facts"][0]["source_intent_ids"] == [3, 5]


def test_planner_archives_old_facts_and_intents_without_dropping_identifiers():
    planner = AssessmentPlanner(
        "https://t.example:18443/benchmark/x/",
        ActionScope(allowed_hosts=("t.example",), allowed_protocols=("https",), allowed_ports=(18443,)),
        evidence=None, model=None,
    )
    state = {
        "goal": "Review the workflow.", "constraints": [], "findings": [], "goals": [],
        "objectives": [], "open_goal_ids": [], "edges": [], "final": False,
        "facts": [{"id": i, "state": "confirmed", "text": f"fact-{i}"} for i in range(15)],
        "intents": [{"id": i, "state": "done", "text": f"intent-{i}"} for i in range(25)],
    }

    context = planner._context(state)

    assert len(context["facts"]) == 12
    assert [item["id"] for item in context["fact_archive"]] == [0, 1, 2]
    assert len(context["intents"]) == 20
    assert [item["id"] for item in context["intent_archive"]] == [0, 1, 2, 3, 4]
    assert context["context_limits"]["facts_archived"] == 3
    assert context["context_limits"]["intents_archived"] == 5


class TruncatingModel:
    model = "recording"

    def __init__(self):
        self.calls = []

    def generate(self, *, system_prompt, user_prompt, max_tokens=None, tools=None, **kwargs):
        self.calls.append((system_prompt, user_prompt, max_tokens))
        if len(self.calls) == 1:
            return SimpleNamespace(
                provider="test", model=self.model, content="reasoning" * 100,
                tool_calls=(), finish_reason="length", raw_response="truncated",
                usage={"prompt_tokens": 1, "completion_tokens": 10000},
            )
        call = PlannerToolCall(
            name="scoped_http_get",
            arguments=json.dumps({"url": "https://t.example:18443/next", "purpose": "continue"}),
            call_id="c2",
        )
        return SimpleNamespace(
            provider="test", model=self.model, content="", tool_calls=(call,),
            finish_reason="tool_calls", raw_response="{}",
            usage={"prompt_tokens": 1, "completion_tokens": 1},
        )


def test_truncated_response_retries_with_compact_decision_context():
    model = TruncatingModel()
    planner = AssessmentPlanner(
        "https://t.example:18443/benchmark/x/",
        ActionScope(allowed_hosts=("t.example",), allowed_protocols=("https",), allowed_ports=(18443,)),
        evidence=None, model=model,
    )
    result = planner({
        "goal": "map the target", "configured_target": "https://t.example:18443/benchmark/x/",
        "constraints": [], "findings": [], "goals": [], "objectives": [], "open_goal_ids": [],
        "final": False, "facts": [{"id": i, "state": "confirmed", "text": f"fact-{i}"} for i in range(15)],
        "intents": [{"id": i, "state": "done", "text": f"intent-{i}"} for i in range(25)],
        "edges": [],
    })

    assert result.intents
    assert len(model.calls) == 2
    assert model.calls[0][2] == 10000
    assert model.calls[1][2] == 6000
    assert "decision_only" in model.calls[1][1]
    assert len(model.calls[1][1]) < len(model.calls[0][1])

