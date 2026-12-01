"""Safe Action Selection(프로젝트 지정 용어).

Proposal Review Pipeline(프로젝트 지정 용어)이 만든
`ReviewedActionProposal` 목록 중에서, 다음에 실행할 수 있는 가장
안전하고 의미 있는 ActionProposal 1개를 고르는 순수 함수를 제공한다.

이 모듈은 실제로 아무 것도 실행하지 않는다. ExecutorRouter/HttpExecutor를
호출하지 않고, Restraint Engine(프로젝트 지정 용어)도 다시 호출하지
않으며, 새로운 ActionProposal도 만들지 않는다. 이미 검토된
`ReviewedActionProposal` 목록만 입력으로 받아, 그중 하나를 선택하거나
선택할 것이 없다고 보고할 뿐이다.

실제 실행은 이후 Runtime/Executor 연결 단계에서 별도로 처리된다.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from tempera.planner.proposal_review import ReviewedActionProposal
from tempera.state.agent_state import ActionProposal

RISK_ORDER: dict[str, int] = {"low": 0, "medium": 1, "high": 2}

REASON_EMPTY_INPUT = "No reviewed actions were provided."
REASON_NO_EXECUTABLE = "No executable non-duplicate action was available."
REASON_ONLY_DUPLICATES = "Executable actions existed, but all were duplicates."
REASON_ONLY_ASK_HUMAN = "Only human-approval actions were available."
REASON_SELECTED = "Selected first low-risk executable non-duplicate action."
REASON_SELECTED_PROMOTED_EXPANSION = (
    "Selected promoted expansion action before other executable actions."
)
REASON_FALLBACK_NO_PROMOTED_EXPANSION = (
    "No promoted expansion action was available; fell back to default safe selection."
)


@dataclass
class SelectedAction:
    """select_next_action()의 선택 결과.

    이 dataclass 자체는 아무 것도 실행하지 않는다. 선택된(또는 선택되지
    않은) 이유를 사람이 읽기 쉬운 형태로 구조화해 보관할 뿐이다.
    """

    action: ActionProposal | None
    selected: bool
    reason: str
    skipped_count: int
    ask_human_count: int
    executable_count: int

    def to_dict(self) -> dict[str, Any]:
        """Report/디버그 출력을 위한 dict 변환."""
        return {
            "selected": self.selected,
            "action": self.action.to_dict() if self.action is not None else None,
            "reason": self.reason,
            "skipped_count": self.skipped_count,
            "ask_human_count": self.ask_human_count,
            "executable_count": self.executable_count,
        }


def _risk_sort_key(reviewed: ReviewedActionProposal) -> int:
    """risk 우선순위: low -> medium -> high. 알 수 없는 risk는 가장 뒤로 보낸다."""
    return RISK_ORDER.get(reviewed.risk, len(RISK_ORDER))


def select_next_action(
    reviewed_actions: list[ReviewedActionProposal],
) -> SelectedAction:
    """검토된 후보 목록 중 다음에 실행할 수 있는 안전한 후보 1개를 고른다.

    이 함수는 어떤 Action도 실제로 실행하지 않고, 새로운 ActionProposal도
    만들지 않으며, Restraint Engine(프로젝트 지정 용어)을 다시 호출하지도
    않는다. 이미 검토된 `ReviewedActionProposal` 목록만 사용한다.

    선택 규칙:
    1. decision == "EXECUTE"인 후보만 선택 대상이다.
    2. duplicate == True인 후보는 제외한다.
    3. requires_human_approval == True인 후보는 제외한다.
    4. risk가 낮은 후보를 우선한다 (low -> medium -> high).
    5. 같은 risk라면 입력 순서를 유지한다(안정 정렬).
    6. decision == "ASK_HUMAN"인 후보는 자동 선택하지 않는다.
    7. decision == "SKIP"인 후보는 선택하지 않는다.
    """
    if not reviewed_actions:
        return SelectedAction(
            action=None,
            selected=False,
            reason=REASON_EMPTY_INPUT,
            skipped_count=0,
            ask_human_count=0,
            executable_count=0,
        )

    skipped_count = sum(1 for r in reviewed_actions if r.decision == "SKIP")
    ask_human_count = sum(1 for r in reviewed_actions if r.decision == "ASK_HUMAN")

    executable_candidates = [
        r
        for r in reviewed_actions
        if r.decision == "EXECUTE" and not r.duplicate and not r.requires_human_approval
    ]
    executable_count = len(executable_candidates)

    if executable_candidates:
        best = min(executable_candidates, key=_risk_sort_key)
        return SelectedAction(
            action=best.action,
            selected=True,
            reason=REASON_SELECTED,
            skipped_count=skipped_count,
            ask_human_count=ask_human_count,
            executable_count=executable_count,
        )

    execute_decisions = [r for r in reviewed_actions if r.decision == "EXECUTE"]
    if execute_decisions:
        # EXECUTE로 판단된 후보는 있었지만, 전부 duplicate이거나
        # requires_human_approval이라 실행 후보에서 제외된 경우.
        all_duplicates = all(r.duplicate for r in execute_decisions)
        reason = REASON_ONLY_DUPLICATES if all_duplicates else REASON_NO_EXECUTABLE
        return SelectedAction(
            action=None,
            selected=False,
            reason=reason,
            skipped_count=skipped_count,
            ask_human_count=ask_human_count,
            executable_count=executable_count,
        )

    if ask_human_count > 0:
        return SelectedAction(
            action=None,
            selected=False,
            reason=REASON_ONLY_ASK_HUMAN,
            skipped_count=skipped_count,
            ask_human_count=ask_human_count,
            executable_count=executable_count,
        )

    return SelectedAction(
        action=None,
        selected=False,
        reason=REASON_NO_EXECUTABLE,
        skipped_count=skipped_count,
        ask_human_count=ask_human_count,
        executable_count=executable_count,
    )


def select_next_action_with_expansion_priority(
    reviewed_actions: list[ReviewedActionProposal],
    promoted_expansion_urls: list[str],
    prefer_promoted_expansions: bool = False,
) -> SelectedAction:
    """Expansion-prioritized Selection(프로젝트 지정 용어).

    기존 `select_next_action()`을 대체하지 않는 optional wrapper다.
    `prefer_promoted_expansions=False`(기본값)이면 `select_next_action(
    reviewed_actions)`와 완전히 동일하게 동작한다 — 이 파라미터가 새
    파이프라인의 기본 동작을 바꾸지 않는다는 것을 보장한다.

    `prefer_promoted_expansions=True`일 때만 정책이 바뀐다:
    1. `reviewed_actions` 중 `decision == "EXECUTE"` &&
       `duplicate == False` && `requires_human_approval == False`
       (`select_next_action()`과 동일한 기본 안전 조건)를 만족하면서,
       `action.url`이 `promoted_expansion_urls`에 포함된 후보만 모은다.
    2. 그 안에서 risk 우선순위(low -> medium -> high)로 정렬해 1개를
       고른다. promoted 후보 사이에서는 risk가 낮은 쪽이 우선이지만,
       promoted 후보 자체는 (EXECUTE/non-duplicate/no-HITL이라는 조건을
       만족하는 한) risk와 무관하게 일반(비-promoted) 후보보다 항상
       우선한다 — 이것이 이 함수가 채택한 우선순위 정책이다.
    3. promoted 후보 중 선택 가능한 것이 하나도 없으면
       `select_next_action(reviewed_actions)`로 그대로 fallback한다.

    이 함수도 아무 것도 실행하지 않는다. 새로운 ActionProposal을
    만들지 않고, Restraint Engine(프로젝트 지정 용어)을 다시 호출하지
    않으며, ExecutorRouter/Executor를 호출하지 않는다.
    """
    if not prefer_promoted_expansions:
        return select_next_action(reviewed_actions)

    if not reviewed_actions:
        return select_next_action(reviewed_actions)

    promoted_url_set = set(promoted_expansion_urls)

    skipped_count = sum(1 for r in reviewed_actions if r.decision == "SKIP")
    ask_human_count = sum(1 for r in reviewed_actions if r.decision == "ASK_HUMAN")
    executable_candidates = [
        r
        for r in reviewed_actions
        if r.decision == "EXECUTE" and not r.duplicate and not r.requires_human_approval
    ]
    executable_count = len(executable_candidates)

    promoted_executable_candidates = [
        r for r in executable_candidates if r.action.url in promoted_url_set
    ]

    if promoted_executable_candidates:
        best = min(promoted_executable_candidates, key=_risk_sort_key)
        return SelectedAction(
            action=best.action,
            selected=True,
            reason=REASON_SELECTED_PROMOTED_EXPANSION,
            skipped_count=skipped_count,
            ask_human_count=ask_human_count,
            executable_count=executable_count,
        )

    fallback = select_next_action(reviewed_actions)
    fallback.reason = REASON_FALLBACK_NO_PROMOTED_EXPANSION
    return fallback
