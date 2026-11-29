"""규칙 기반으로 다음 Action Proposal을 생성하는 SimplePlanner.

Planner는 Action Proposal만 만들 뿐 직접 실행하지 않는다.
이번 PoC는 LLM 없이 순서를 미리 정해둔 deterministic 흐름을 보여준다.
나중에 이 클래스를 ExodusPlanner / LLMPlanner로 교체할 수 있도록
"다음 Action을 제안한다"는 인터페이스만 유지한다.
"""
from __future__ import annotations

from tempera.state.agent_state import ActionProposal, AgentState, Target


class SimplePlanner:
    """PoC 데모용 규칙 기반 Planner.

    step 번호에 따라 정해진 Action Proposal을 순서대로 반환한다.
    - step 1: GET / 제안
    - step 2: 같은 GET / 를 다시 제안 (Duplicate SKIP 확인용)
    - step 3: POST /profile 제안 (위험 행동 ASK_HUMAN 확인용)
    - step 4 이후: None을 반환해 종료
    """

    def propose_next_action(
        self, state: AgentState, step: int
    ) -> ActionProposal | None:
        """현재 State와 step 번호를 보고 다음 Action Proposal을 만든다."""
        target: Target = state.target

        if step == 1:
            return ActionProposal(
                action_type="http_request",
                method="GET",
                url=target.url,
                reason="웹 서비스가 응답하는지 확인하기 위함",
                risk="low",
                may_modify_state=False,
            )

        if step == 2:
            # 의도적으로 같은 GET 요청을 다시 제안하여 Restraint Engine의
            # Duplicate SKIP 판단을 보여준다.
            return ActionProposal(
                action_type="http_request",
                method="GET",
                url=target.url,
                reason="응답을 다시 확인하기 위함 (중복 제안 예시)",
                risk="low",
                may_modify_state=False,
            )

        if step == 3:
            # 상태 변경 가능성이 있는 위험 행동을 제안하여 ASK_HUMAN 판단을 보여준다.
            return ActionProposal(
                action_type="http_request",
                method="POST",
                url=f"{target.url.rstrip('/')}/profile",
                reason="프로필 변경 엔드포인트의 동작을 확인하기 위함",
                risk="high",
                may_modify_state=True,
            )

        return None
