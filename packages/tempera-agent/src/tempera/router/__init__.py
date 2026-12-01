"""Executor Router 패키지.

Executor Router는 ActionProposal의 action_type에 따라 적절한 Executor로
실행을 라우팅하는 역할을 한다.

현재 지원:
- http_request -> HttpExecutor

향후 지원 예정:
- browser_action -> BrowserExecutor (미구현)
"""
from .executor_router import ExecutorRouter

__all__ = ["ExecutorRouter"]
