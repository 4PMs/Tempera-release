"""The executor's retry path must use the Retry-After the target sent."""
from typing import ClassVar

from tempera.executor.http_executor import HttpExecutor
from tempera.executor.request_budget import RequestBudget
from tempera.state.agent_state import ActionProposal


class _Response:
    status_code = 429
    headers: ClassVar[dict[str, str]] = {"Retry-After": "2"}
    url = "http://127.0.0.1:9/probe"
    encoding = "utf-8"

    def iter_content(self, chunk_size=8192):
        return iter([b""])

    def close(self):
        pass


class _Session:
    def request(self, *_args, **_kwargs):
        return _Response()


class _Sessions:
    def get(self, _ref, *, url=None):
        del url
        return _Session()

    def resolve_secret(self, ref):
        raise AssertionError(f"no secret expected: {ref}")

    def secret_values(self):
        return ()

    def close(self):
        pass


def test_executor_waits_for_retry_after():
    slept = []
    executor = HttpExecutor(
        session_manager=_Sessions(),
        request_budget=RequestBudget(
            max_retries=1,
            retry_backoff_seconds=0.0,
            max_retry_delay_seconds=8.0,
            sleeper=slept.append,
        ),
    )
    action = ActionProposal(
        method="GET", url="http://127.0.0.1:9/probe", reason="probe", risk="low"
    )

    result = executor.execute(action)

    assert slept == [2.0]
    assert result.attempt_count == 2
    assert len(result.previous_attempts) == 1
    assert result.response["status_code"] == 429


def test_executor_does_not_wait_without_retry_after():
    slept = []

    class _NoHeader(_Response):
        headers: ClassVar[dict[str, str]] = {}

    class _NoHeaderSession(_Session):
        def request(self, *_args, **_kwargs):
            return _NoHeader()

    class _NoHeaderSessions(_Sessions):
        def get(self, _ref, *, url=None):
            del url
            return _NoHeaderSession()

    executor = HttpExecutor(
        session_manager=_NoHeaderSessions(),
        request_budget=RequestBudget(
            max_retries=1, retry_backoff_seconds=0.0, sleeper=slept.append
        ),
    )
    action = ActionProposal(
        method="GET", url="http://127.0.0.1:9/probe", reason="probe", risk="low"
    )

    executor.execute(action)

    assert slept == []
