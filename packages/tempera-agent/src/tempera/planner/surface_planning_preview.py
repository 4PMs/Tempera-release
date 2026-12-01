"""Surface Planning Preview Mode(프로젝트 지정 용어).

Surface Memory(프로젝트 지정 용어), Surface-to-Action Proposal(프로젝트
지정 용어), Proposal Review Pipeline(프로젝트 지정 용어), Safe Action
Selection(프로젝트 지정 용어)을 한 번에 이어붙여, 현재
`AgentState.attack_surfaces`를 기반으로 다음 행동 후보를 preview
형태로 계산한다.

이 모듈은 실제로 아무 것도 실행하지 않는다. ExecutorRouter/HttpExecutor를
import하거나 호출하지 않으며, AgentState를 mutate하지도 않는다.
`build_surface_planning_preview()`가 반환하는 `SurfacePlanningPreviewResult`
안의 `selected_action`은 "다음에 실행 가능해 보이는 후보"일 뿐, 실제로
실행된 Action이 아니다. Runtime/Executor 연결은 이후 별도 단계에서
처리된다.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from tempera.planner.action_selection import (
    SelectedAction,
    select_next_action_with_expansion_priority,
)
from tempera.planner.expansion_following import (
    get_promoted_expansion_urls,
    selected_action_is_from_promoted_expansion,
)
from tempera.planner.proposal_review import (
    ReviewedActionProposal,
    review_action_proposals,
)
from tempera.planner.surface_actions import propose_actions_for_surfaces
from tempera.restraint.restraint_engine import RestraintEngine
from tempera.state.agent_state import AgentState


@dataclass
class SurfacePlanningPreviewResult:
    """`build_surface_planning_preview()`의 결과.

    이 dataclass 자체는 아무 것도 실행하지 않는다. Surface Memory부터
    Safe Action Selection까지 이어지는 preview 계산 결과를 한 곳에
    모아두는 요약일 뿐이다.

    expansion_candidate_count / promoted_expansion_count는
    Surface Expansion Re-preview(프로젝트 지정 용어)를 위한 필드로,
    Response-driven Surface Expansion(프로젝트 지정 용어)이
    발견/승격한 후보 수를 보여준다. 둘 다 기본값 0을 가지므로 기존
    호출부(state.surface_expansion_candidates가 없던 시절의 테스트 등)를
    깨지 않는다.
    """

    surface_count: int
    candidate_count: int
    reviewed_count: int
    executable_count: int
    skipped_count: int
    ask_human_count: int
    selected_action: SelectedAction
    reviewed_actions: list[ReviewedActionProposal]
    expansion_candidate_count: int = 0
    promoted_expansion_count: int = 0
    promoted_expansion_urls: list[str] = field(default_factory=list)
    selected_from_promoted_expansion: bool = False
    prefer_promoted_expansions: bool = False
    invalid_candidate_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        """Report/디버그 출력을 위한 dict 변환."""
        return {
            "surface_count": self.surface_count,
            "candidate_count": self.candidate_count,
            "reviewed_count": self.reviewed_count,
            "invalid_candidate_count": self.invalid_candidate_count,
            "executable_count": self.executable_count,
            "skipped_count": self.skipped_count,
            "ask_human_count": self.ask_human_count,
            "selected_action": self.selected_action.to_dict(),
            "reviewed_actions": [r.to_dict() for r in self.reviewed_actions],
            "expansion_candidate_count": self.expansion_candidate_count,
            "promoted_expansion_count": self.promoted_expansion_count,
            "promoted_expansion_urls": list(self.promoted_expansion_urls),
            "selected_from_promoted_expansion": self.selected_from_promoted_expansion,
            "prefer_promoted_expansions": self.prefer_promoted_expansions,
        }


def count_expansion_surfaces(state: AgentState) -> dict[str, int]:
    """Surface Expansion Re-preview(프로젝트 지정 용어)를 위한 요약 카운트.

    state.surface_expansion_candidates를 읽기만 하고 아무 것도
    mutate하지 않는다. Response-driven Surface Expansion(프로젝트
    지정 용어)이 발견한 전체 후보 수(expansion_candidate_count)와,
    그중 same-origin이라 attack_surfaces로 실제 승격된 후보 수
    (promoted_expansion_count)를 각각 센다.
    """
    candidates = state.surface_expansion_candidates
    expansion_candidate_count = len(candidates)
    promoted_expansion_count = sum(1 for c in candidates if c.promoted_to_surface)
    return {
        "expansion_candidate_count": expansion_candidate_count,
        "promoted_expansion_count": promoted_expansion_count,
    }


def build_surface_planning_preview(
    state: AgentState,
    restraint_engine: RestraintEngine | None = None,
    prefer_promoted_expansions: bool = False,
) -> SurfacePlanningPreviewResult:
    """state.attack_surfaces를 기반으로 다음 행동 후보 preview를 계산한다.

    흐름:
    1. state.attack_surfaces를 읽는다.
    2. propose_actions_for_surfaces()로 후보 ActionProposal 목록을 만든다.
    3. review_action_proposals()로 Restraint Engine(프로젝트 지정 용어)
       검토 결과를 만든다.
    4. select_next_action() 또는(옵션이 켜졌으면)
       select_next_action_with_expansion_priority()로 안전한 후보
       1개를 선택한다.
    5. 전체 요약을 SurfacePlanningPreviewResult로 반환한다.

    실제 실행은 하지 않으며, state를 mutate하지 않는다. ExecutorRouter,
    HttpExecutor는 이 함수 안 어디에서도 사용되지 않는다.

    prefer_promoted_expansions는 기본값 False다. False이면 기존과
    완전히 동일하게 select_next_action(reviewed_actions)를 사용한다.
    True일 때만 Expansion-prioritized Selection(프로젝트 지정 용어)
    정책(select_next_action_with_expansion_priority)이 적용된다.
    """
    surfaces = state.attack_surfaces
    surface_count = len(surfaces)

    candidates = propose_actions_for_surfaces(surfaces)
    candidate_count = len(candidates)

    # Surface discovery can describe query parameters that are forbidden by the
    # action schema. A preview candidate is not an executable proposal: exclude
    # only invalid candidates here, without changing execution validation.
    valid_candidates = []
    invalid_candidate_count = 0
    for candidate in candidates:
        try:
            candidate.validate()
        except (TypeError, ValueError):
            invalid_candidate_count += 1
            continue
        valid_candidates.append(candidate)

    reviewed_actions = review_action_proposals(state, valid_candidates, restraint_engine)
    reviewed_count = len(reviewed_actions)

    promoted_expansion_urls = get_promoted_expansion_urls(state)

    selected_action = select_next_action_with_expansion_priority(
        reviewed_actions, promoted_expansion_urls, prefer_promoted_expansions
    )

    skipped_count = sum(1 for r in reviewed_actions if r.decision == "SKIP")
    ask_human_count = sum(1 for r in reviewed_actions if r.decision == "ASK_HUMAN")

    expansion_counts = count_expansion_surfaces(state)
    selected_from_promoted_expansion = selected_action_is_from_promoted_expansion(
        state, selected_action
    )

    return SurfacePlanningPreviewResult(
        surface_count=surface_count,
        candidate_count=candidate_count,
        reviewed_count=reviewed_count,
        invalid_candidate_count=invalid_candidate_count,
        executable_count=selected_action.executable_count,
        skipped_count=skipped_count,
        ask_human_count=ask_human_count,
        selected_action=selected_action,
        reviewed_actions=reviewed_actions,
        expansion_candidate_count=expansion_counts["expansion_candidate_count"],
        promoted_expansion_count=expansion_counts["promoted_expansion_count"],
        promoted_expansion_urls=promoted_expansion_urls,
        selected_from_promoted_expansion=selected_from_promoted_expansion,
        prefer_promoted_expansions=prefer_promoted_expansions,
    )
