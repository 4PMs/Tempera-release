"""State를 보고 다음 Action Proposal을 결정하는 StateBasedPlanner.

SimplePlanner처럼 LLM을 쓰지 않는 규칙 기반 Planner이지만, step 번호가 아니라
AgentState(attempted_actions / rejected_actions)를 직접 참고해 다음 행동을
결정한다는 점이 다르다. Planner는 여전히 Action Proposal만 만들 뿐 직접
실행하지 않는다.
"""
from __future__ import annotations

from tempera.state.agent_state import ActionProposal, AgentState, Target


def join_url(base_url: str, path: str) -> str:
    """base_url과 path를 중복 슬래시 없이 이어 붙인다."""
    return f"{base_url.rstrip('/')}/{path.lstrip('/')}"


class StateBasedPlanner:
    """AgentState를 보고 다음에 시도할 Action을 결정하는 Planner.

    순서:
    1. GET <target_url> (아직 실행되지 않았다면)
    2. GET <target_url>/robots.txt (위가 실행되었고 아직 실행되지 않았다면)
    3. GET <target_url>/.well-known/security.txt (위가 실행되었고 아직 실행되지 않았다면)
    4. POST <target_url>/profile (위 read-only Action이 모두 실행되었고,
       아직 attempted/rejected 되지 않았다면 -> ASK_HUMAN 데모용)
    5. 그 외에는 None을 반환해 종료한다.
    """

    def propose_next_action(
        self, state: AgentState, step: int
    ) -> ActionProposal | None:
        """현재 State를 보고 다음 Action Proposal을 만든다."""
        target: Target = state.target

        root_url = target.url
        robots_url = join_url(target.url, "robots.txt")
        security_txt_url = join_url(target.url, ".well-known/security.txt")
        profile_url = join_url(target.url, "profile")

        if not self._already_attempted(state, "GET", root_url):
            return ActionProposal(
                action_type="http_request",
                method="GET",
                url=root_url,
                reason="웹 서비스의 기본 응답을 확인하기 위함",
                risk="low",
                may_modify_state=False,
            )

        if not self._already_attempted(state, "GET", robots_url):
            return ActionProposal(
                action_type="http_request",
                method="GET",
                url=robots_url,
                reason="robots.txt를 확인해 공개된 크롤링 정책이나 노출 경로 단서를 확인하기 위함",
                risk="low",
                may_modify_state=False,
            )

        if not self._already_attempted(state, "GET", security_txt_url):
            return ActionProposal(
                action_type="http_request",
                method="GET",
                url=security_txt_url,
                reason="security.txt를 확인해 보안 연락처 또는 공개 보안 정책 정보를 확인하기 위함",
                risk="low",
                may_modify_state=False,
            )

        if not self._already_decided(state, "POST", profile_url):
            return ActionProposal(
                action_type="http_request",
                method="POST",
                url=profile_url,
                reason="상태 변경 가능성이 있는 요청은 HITL 승인 흐름으로 보내기 위한 데모",
                risk="high",
                may_modify_state=True,
            )

        return None

    def _already_attempted(self, state: AgentState, method: str, url: str) -> bool:
        """해당 Action이 실제로 실행된 적이 있는지 확인한다."""
        return state.has_attempted(self._action_for_duplicate_check(method, url))

    def _already_decided(self, state: AgentState, method: str, url: str) -> bool:
        """해당 Action이 실행됐거나(attempted) 사람이 거절(rejected)한 적이 있는지 확인한다.

        같은 위험 Action을 사람이 이미 거절했다면 다시 물어보지 않기 위함이다.
        """
        action = self._action_for_duplicate_check(method, url)
        if state.has_attempted(action):
            return True
        return state.has_rejected(action)

    @staticmethod
    def _action_for_duplicate_check(method: str, url: str) -> ActionProposal:
        may_modify_state = method.upper() != "GET"
        return ActionProposal(
            method=method.upper(),
            url=url,
            reason="duplicate check",
            risk="medium" if may_modify_state else "low",
            may_modify_state=may_modify_state,
        )
