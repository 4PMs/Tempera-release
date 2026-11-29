"""Expansion-following Safe Execution(프로젝트 지정 용어).

Response-driven Surface Expansion(프로젝트 지정 용어)이 same-origin이라
승격한(`promoted_to_surface=True`) surface가, 기존 Surface Planning
Preview Mode(프로젝트 지정 용어) -> Proposal Review Pipeline(프로젝트
지정 용어) -> Safe Action Selection(프로젝트 지정 용어) -> Preview-selected
Safe HTTP Execution(프로젝트 지정 용어) 흐름에 자연스럽게 들어갈 수
있음을 분석/검증하기 위한 헬퍼 함수들을 제공한다.

이 모듈은 새로운 실행기가 아니다. 여기 있는 모든 함수는 실행하지
않고, State를 mutate하지 않으며, 이미 계산된 결과(state,
reviewed_actions, selected_action)를 읽어 "expansion에서 승격된
URL과 관련이 있는지"만 판별한다. 실제 실행 여부는 여전히 기존
Restraint Engine(프로젝트 지정 용어)/Safe Action Selection/
Preview-selected Safe HTTP Execution의 안전 조건이 그대로 결정한다.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from tempera.state.agent_state import AgentState

if TYPE_CHECKING:
    from tempera.planner.action_selection import SelectedAction
    from tempera.planner.proposal_review import ReviewedActionProposal


def get_promoted_expansion_urls(state: AgentState) -> list[str]:
    """state.surface_expansion_candidates 중 promoted_to_surface=True인
    discovered_url 목록을 순서를 유지하며 중복 없이 반환한다.

    이 함수는 State를 mutate하지 않는다. 새 요청을 만들거나 실행하지
    않는다 — 단순히 이미 기록된 후보를 읽어 필터링할 뿐이다.
    """
    urls: list[str] = []
    seen: set[str] = set()
    for candidate in state.surface_expansion_candidates:
        if not candidate.promoted_to_surface:
            continue
        if candidate.discovered_url in seen:
            continue
        seen.add(candidate.discovered_url)
        urls.append(candidate.discovered_url)
    return urls


def reviewed_actions_for_promoted_expansions(
    state: AgentState,
    reviewed_actions: list[ReviewedActionProposal],
) -> list[ReviewedActionProposal]:
    """reviewed_actions 중 action.url이 promoted expansion URL에
    해당하는 항목만 반환한다.

    이 함수는 아무 것도 실행하지 않는다. 이미 계산된
    `reviewed_actions`(Proposal Review Pipeline의 결과)를 필터링만
    한다.
    """
    promoted_urls = set(get_promoted_expansion_urls(state))
    return [r for r in reviewed_actions if r.action.url in promoted_urls]


def selected_action_is_from_promoted_expansion(
    state: AgentState,
    selected_action: SelectedAction,
) -> bool:
    """selected_action.action.url이 promoted expansion URL이면 True를 반환한다.

    Safe Action Selection(프로젝트 지정 용어)이 이미 고른 결과를 읽어
    "이 선택이 expansion으로 발견된 surface에서 온 것인지"만 표시하는
    metadata 판별 함수다. 이 함수 자체는 아무 것도 실행하지 않는다.
    """
    if not selected_action.selected or selected_action.action is None:
        return False
    return selected_action.action.url in get_promoted_expansion_urls(state)
