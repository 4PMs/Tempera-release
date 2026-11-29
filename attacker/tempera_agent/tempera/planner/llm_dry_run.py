"""LLM Planner Dry-run Integration(프로젝트 지정 용어).

LLM Planner를 실제 Model Relay Client / Prompt Builder / Parser와
연결하되, 이 단계에서는 절대 실행하지 않고 dry-run preview만
만든다.

핵심 흐름(모두 이미 구현된 기존 부품을 그대로 연결한다):

1. `build_llm_planner_prompt(state, ...)` — AgentState를 안전한
   prompt로 변환한다(LLM Planner Prompt Builder, 변경 없음).
2. `ModelRelayClient(relay_url).complete(request)` — relay_url로
   prompt를 보내고 응답 text를 받는다(Model Relay Client, 변경
   없음).
3. `parse_llm_action_proposals(response.text, ...)` — 신뢰할 수
   없는 LLM 응답을 검증해 안전한 ActionProposal 후보만 통과시킨다
   (LLM ActionProposal Parser, 변경 없음).
4. `review_action_proposals(state, proposals)` — Restraint
   Engine으로 각 후보를 사전 검토한다(Proposal Review Pipeline,
   변경 없음).
5. `select_next_action(reviewed)` — 검토 결과 중 다음 실행
   "후보" 1개를 고른다(Safe Action Selection, 변경 없음).
6. 이 모든 결과를 `LLMPlannerDryRunResult`로 모아서 반환한다.
7. 이 모듈은 6번까지만 하고 끝난다 — 어떤 HTTP 요청도 만들지
   않고, `ExecutorRouter`/`HttpExecutor`를 import하지도 호출하지도
   않는다.

`run_llm_planner_dry_run()`이 반환하는 `selected`는 "다음에 실행할
수 있는 후보"일 뿐, 실제로 실행된 것이 아니다. `AgentState`가
가진 `execute_selected_preview_action` config와도 이 모듈은 완전히
독립적이다 — 그 config가 무엇이든, 이 dry-run 함수는 절대
실행하지 않는다.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from tempera.planner.action_selection import select_next_action
from tempera.planner.llm_action_parser import parse_llm_action_proposals
from tempera.planner.llm_prompt_builder import build_llm_planner_prompt
from tempera.planner.model_relay_client import (
    ModelRelayClient,
    ModelRelayError,
    ModelRelayRequest,
)
from tempera.planner.proposal_review import review_action_proposals
from tempera.state.agent_state import AgentState


@dataclass
class LLMPlannerDryRunResult:
    """run_llm_planner_dry_run()의 결과.

    이 dataclass는 "실행 결과"가 아니라 "미리보기 결과"다.
    `selected`가 채워져 있어도 그것은 여전히 실행되지 않은
    ActionProposal 후보일 뿐이며, 이 결과 어디에도 `executed`나
    `action_id`, `evidence_event_id` 같은 "실제로 실행됐다"는
    의미의 필드는 존재하지 않는다.
    """

    enabled: bool = True
    relay_called: bool = False
    parsed_count: int = 0
    rejected_count: int = 0
    reviewed_count: int = 0
    executable_count: int = 0
    ask_human_count: int = 0
    skipped_count: int = 0
    selected: dict[str, Any] | None = None
    rejected: list[dict[str, Any]] = field(default_factory=list)
    planner_notes: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    prompt_metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Report/디버그 출력을 위한 dict 변환.

        이 dict는 dry-run "preview"의 요약일 뿐이며, 실행 여부를
        나타내는 필드(`executed` 등)를 포함하지 않는다.
        """
        return {
            "enabled": self.enabled,
            "relay_called": self.relay_called,
            "parsed_count": self.parsed_count,
            "rejected_count": self.rejected_count,
            "reviewed_count": self.reviewed_count,
            "executable_count": self.executable_count,
            "ask_human_count": self.ask_human_count,
            "skipped_count": self.skipped_count,
            "selected": dict(self.selected) if self.selected is not None else None,
            "rejected": [dict(entry) for entry in self.rejected],
            "planner_notes": dict(self.planner_notes),
            "error": self.error,
            "prompt_metadata": dict(self.prompt_metadata),
            "note": "dry-run preview only; no proposal was executed",
        }


def _error_result(
    error_message: str, *, prompt_metadata: dict[str, Any] | None = None
) -> LLMPlannerDryRunResult:
    return LLMPlannerDryRunResult(
        enabled=True,
        relay_called=False,
        error=error_message,
        prompt_metadata=dict(prompt_metadata or {}),
    )


def run_llm_planner_dry_run(
    state: AgentState,
    *,
    goal: str,
    relay_url: str,
    model: str,
    allowed_hosts: list[str] | None = None,
    policy: dict[str, Any] | None = None,
    tool_summary: list[Any] | None = None,
    timeout_seconds: int = 30,
) -> LLMPlannerDryRunResult:
    """LLM Planner 후보를 dry-run으로 미리보기만 한다. 절대 실행하지 않는다.

    이 함수는 `state`를 변경하지 않는다. `review_action_proposals()`
    가 내부적으로 `state.has_attempted()`/`state.scope` 등을 "읽는"
    것은 허용되지만(Restraint Engine의 판단에 필요하므로), 이 함수
    자체는 `state`의 어떤 속성도 대입(assign)하거나, 리스트에
    append하거나, 메서드로 상태를 기록하지 않는다.

    이 함수는 `tempera.executor`나 `tempera.router.executor_router`를
    import하지 않는다 — HTTP 요청을 만들 수 있는 어떤 컴포넌트도
    이 함수 안에 존재하지 않는다.

    실패 처리:
    - `ModelRelayClient.complete()`가 `ModelRelayError`를 내면, 그
      예외를 바깥으로 전파하지 않고 `LLMPlannerDryRunResult.error`
      에 기록한 뒤 그대로 반환한다.
    - relay가 정상 응답했지만 `parse_llm_action_proposals()`가
      전부(또는 일부) 거부하면, 그 거부 내역은 `rejected_count`/
      `rejected`에 그대로 반영되고, `error`는 `None`으로 남는다
      (파싱 실패는 "오류"가 아니라 "정상적으로 거부된 결과"로
      취급한다 — LLM 출력은 원래 신뢰하지 않기 때문이다).
    """
    prompt = build_llm_planner_prompt(
        state,
        goal=goal,
        policy=policy,
        tool_summary=tool_summary,
    )

    client = ModelRelayClient(relay_url, timeout_seconds=timeout_seconds)
    request = ModelRelayRequest(
        model=model,
        system_prompt=prompt.system_prompt,
        user_prompt=prompt.user_prompt,
    )

    try:
        relay_response = client.complete(request)
    except ModelRelayError as exc:
        return _error_result(str(exc), prompt_metadata=prompt.metadata)

    parsed = parse_llm_action_proposals(
        relay_response.text,
        base_url=state.target.url,
        allowed_hosts=allowed_hosts,
    )

    reviewed = review_action_proposals(state, parsed.proposals)
    skipped_count = sum(1 for r in reviewed if r.decision == "SKIP")
    ask_human_count = sum(1 for r in reviewed if r.decision == "ASK_HUMAN")
    executable_count = sum(
        1
        for r in reviewed
        if r.decision == "EXECUTE" and not r.duplicate and not r.requires_human_approval
    )

    selection = select_next_action(reviewed)
    selected_dict = selection.to_dict() if selection.selected else None

    return LLMPlannerDryRunResult(
        enabled=True,
        relay_called=True,
        parsed_count=len(parsed.proposals),
        rejected_count=len(parsed.rejected),
        reviewed_count=len(reviewed),
        executable_count=executable_count,
        ask_human_count=ask_human_count,
        skipped_count=skipped_count,
        selected=selected_dict,
        rejected=list(parsed.rejected),
        planner_notes=dict(parsed.planner_notes),
        error=None,
        prompt_metadata=dict(prompt.metadata),
    )
