"""Profile 기반 read-only discovery Planner.

이 Planner는 특정 Target 이름이나 target-specific endpoint를 코드에
hardcoding하지 않고, config의 target_profile에 정의된 path를 읽어
read-only HTTP ActionProposal을 생성한다.

설계 원칙:
- Target 전용 Planner를 만들지 않는다.
- Planner 코드 안에 target-specific endpoint를 hardcoding하지 않는다.
- Target별 hint는 config의 target_profile에만 둔다.
- 이번 Planner는 read-only GET ActionProposal만 생성한다.
"""
from __future__ import annotations

from tempera.state.agent_state import ActionProposal, AgentState


def join_url(target_url: str, path: str) -> str:
    """target_url과 path를 중복 슬래시 없이 결합한다.

    target_url 끝이 '/'이고 path 시작이 '/'여도 결과에는 '/'가 하나만 나온다.
    query string이 path에 포함되어 있으면 그대로 보존한다.
    """
    base = target_url.rstrip("/")
    clean_path = path.lstrip("/")
    return f"{base}/{clean_path}"


class ProfileGuidedDiscoveryPlanner:
    """target_profile의 path 목록을 순서대로 읽어 ActionProposal을 생성하는 Planner.

    constructor에서 target_url과 target_profile을 받는다.
    target_profile에서 seed_paths와 known_readonly_paths를 읽는다.
    먼저 seed_paths를 순서대로 제안하고, 그 다음 known_readonly_paths를
    순서대로 제안한다.
    각 path는 target_url과 안전하게 결합한다.
    이미 attempted_actions 또는 observed_urls에 있는 URL은 다시 제안하지 않는다.
    더 이상 제안할 URL이 없으면 None을 반환한다.
    """

    def __init__(self, target_url: str, target_profile: dict):
        self.target_url = target_url.rstrip("/")
        self.seed_paths: list[str] = target_profile.get("seed_paths", [])
        self.known_readonly_paths: list[str] = target_profile.get(
            "known_readonly_paths", []
        )
        self._proposal_index = 0
        self._urls: list[str] = []

    def _ensure_urls(self) -> None:
        """아직 URL 목록을 구축하지 않았으면 한 번만 구축한다."""
        if self._urls:
            return
        for path in self.seed_paths:
            self._urls.append(join_url(self.target_url, path))
        for path in self.known_readonly_paths:
            self._urls.append(join_url(self.target_url, path))

    def propose_next_action(
        self, state: AgentState, step: int
    ) -> ActionProposal | None:
        """현재 State를 보고 다음 Action Proposal을 만든다.

        target_profile에 정의된 seed_paths와 known_readonly_paths를 순서대로
        제안하되, 이미 attempted_actions나 observed_urls에 있는 URL은 건너뛴다.
        """
        self._ensure_urls()

        # 이미 제안했지만 건너뛴(ignored) URL은 제안 목록에서 제거하고,
        # 아직 제안하지 않은 다음 URL을 찾는다.
        while self._proposal_index < len(self._urls):
            url = self._urls[self._proposal_index]
            self._proposal_index += 1
            if self._is_duplicate(state, url):
                continue
            return ActionProposal(
                action_type="http_request",
                method="GET",
                url=url,
                reason=(
                    f"target_profile 기반 read-only discovery: "
                    f"{url}을(를) 확인한다."
                ),
                risk="low",
                may_modify_state=False,
            )

        return None

    def _is_duplicate(self, state: AgentState, url: str) -> bool:
        """동일 logical GET이 이미 실행됐거나 관측됐는지 확인한다."""
        action = ActionProposal(
            method="GET",
            url=url,
            reason="duplicate check",
            risk="low",
            may_modify_state=False,
        )
        return state.has_attempted(action) or state.has_observed(action)




