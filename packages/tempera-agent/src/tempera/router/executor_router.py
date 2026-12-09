"""Action을 action_type에 따라 적절한 Executor로 라우팅하는 ExecutorRouter.

ExecutorRouter는 LLM이나 Planner 로직을 모른다. action_type 필드만 보고
실행기를 선택한다.

ExecutorRouter 자체는 scope/approval을 판단하지 않는다. Production 구성에서는
PolicyGate의 schema -> ScopeGuard -> Restraint/HITL preflight를 통과한
immutable action snapshot에 대해 발급된 single-use execution grant를 검증하고,
검증된 snapshot에만 executor transport authorization을 부여한다.

현재 지원:
- http_request -> HttpExecutor.execute(action)
- shell_command -> 주입된 container shell executor (container 모드만)

향후 지원 예정:
- browser_action -> BrowserExecutor (미구현)

shell_command는 container 실행 모드에서 shell_executor가 주입된 경우에만
실행한다. file_write는 아직 executor가 없어 실행하지 않는다.

Unsupported action_type(및 executor가 아직 없는 schema-valid action_type)은
예외를 발생시키지 않고 구조화된 error result를 반환한다. 이는 전체 Agent
Runtime이 죽지 않도록 하기 위함이다.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from types import MappingProxyType
from typing import Any

from tempera.executor.container_shell_executor import ShellExecutionAuthorization
from tempera.executor.http_executor import HttpExecutionAuthorization, HttpExecutor
from tempera.executor.kali_tool_executor import KaliToolExecutor
from tempera.executor.protocol import ExecutorBinding, RouterAuthorizedExecutor
from tempera.router.execution_grant import ExecutionGrant, ExecutionGrantIssuer
from tempera.state.action_envelope import ActionEnvelope
from tempera.state.agent_state import ActionProposal

# Web Runtime(기본값)을 가리키는 execution_mode. ExecutorRouter의 기본값이며,
# 이 값일 때는 shell_executor가 주입되어 있어도 절대 호출하지 않는다.
WEB_EXECUTION_MODE: str = "web"

# Docker container 안에서 shell_command를 실행하는 모드.
CONTAINER_EXECUTION_MODE: str = "container"

# schema(ActionProposal.ALLOWED_ACTION_TYPES)에는 유효하지만, 이 Router가
# 아직 연결할 Executor가 없는 action_type. file_write는 이번 작업 범위에서도
# 구현하지 않는다 -- 여기 있는 동안은 항상 실행 불가로 처리된다. shell_command는
# execution_mode == CONTAINER_EXECUTION_MODE이고 shell_executor가 주입된
# 경우에만 이 목록에서 제외된 것처럼 동작한다(아래 execute() 참고).
SCHEMA_VALID_BUT_EXECUTOR_UNAVAILABLE: tuple[str, ...] = (
    "shell_command",
    "file_write",
    "mobile_device_baseline",
    "mobile_app_profile",
)


def _empty_execution_result(method: str, url: str, error_message: str) -> dict[str, Any]:
    """Unsupported action_type 등 실행 불가 상황에 사용할 오류 result dict.

    HttpExecutionResult와 호환되는 필드를 가진 dict를 반환한다.
    """
    return {
        "request": {"method": method.upper(), "url": url},
        "response": {
            "status_code": None,
            "headers": {},
            "content_type": None,
            "body_preview": "",
            "body_truncated": False,
        },
        "elapsed_ms": 0.0,
        "error": error_message,
        "wire_attempted": False,
        "blocked_before_wire": True,
        "attempt_count": 0,
        "previous_attempts": (),
    }


class _RouterExecutorAdapter:
    """Router-owned capability boundary for one trusted extension executor."""

    __slots__ = ("__executor", "__transport_token")

    def __init__(
        self,
        executor: RouterAuthorizedExecutor,
        transport_token: object,
    ) -> None:
        self.__executor = executor
        self.__transport_token = transport_token

    def execute(
        self,
        action: ActionProposal,
        *,
        authorization: object | None = None,
    ) -> Any:
        if authorization is not self.__transport_token:
            return _empty_execution_result(
                method=getattr(action, "method", ""),
                url=getattr(action, "url", ""),
                error_message="validated transport authorization required",
            )
        return self.__executor._execute_authorized(action)


class ExecutorRouter:
    """ActionProposal의 action_type에 따라 Executor로 실행을 라우팅한다.

    constructor에서 http_executor를 받는다. 선택적으로 shell_executor와
    execution_mode를 받을 수 있다 -- 둘 다 기본값(None / "web")일 때는
    기존 동작(http_request만 실행, shell_command/file_write는 executor
    unavailable)과 완전히 동일하다.

    execute(action)는 action.action_type에 따라 적절한 executor로 실행을
    위임하고 결과를 반환한다. 지원되지 않는 action은 구조화된 error dict를
    반환한다.
    """

    def __init__(
        self,
        http_executor: HttpExecutor,
        shell_executor: Any | None = None,
        execution_mode: str = WEB_EXECUTION_MODE,
        execution_grant_issuer: ExecutionGrantIssuer | None = None,
        kali_executor: KaliToolExecutor | None = None,
        *,
        executor_bindings: Iterable[ExecutorBinding] = (),
    ) -> None:
        self.http_executor = http_executor
        self.shell_executor = shell_executor
        self.kali_executor = kali_executor
        self.execution_mode = execution_mode
        self.__execution_grant_issuer = execution_grant_issuer
        self.requires_execution_grant = execution_grant_issuer is not None
        self.__transport_token = object()
        executor_bindings = tuple(executor_bindings)

        bindings: dict[str, ExecutorBinding] = {
            "http_request": ExecutorBinding(
                action_type="http_request",
                executor=http_executor,
                authorization_factory=self._http_authorization,
            )
        }
        if (
            execution_mode == CONTAINER_EXECUTION_MODE
            and shell_executor is not None
        ):
            bindings["shell_command"] = ExecutorBinding(
                action_type="shell_command",
                executor=shell_executor,
                authorization_factory=self._shell_authorization,
            )
        if (
            execution_mode == CONTAINER_EXECUTION_MODE
            and kali_executor is not None
        ):
            bindings["kali_tool"] = ExecutorBinding(
                action_type="kali_tool",
                executor=kali_executor,
                authorization_factory=self._kali_authorization,
            )
        for binding in executor_bindings:
            if binding.action_type in bindings:
                raise ValueError(
                    f"duplicate executor binding for {binding.action_type!r}"
                )
            bindings[binding.action_type] = binding
            if self.requires_execution_grant and (
                not isinstance(binding.executor, RouterAuthorizedExecutor)
                or binding.executor.__class__.execute
                is not RouterAuthorizedExecutor.execute
                or binding.executor.__class__._bind_transport_authority
                is not RouterAuthorizedExecutor._bind_transport_authority
            ):
                raise TypeError(
                    f"executor binding {binding.action_type!r} must expose "
                    "the sealed router transport authority boundary"
                )

        custom_executor_adapters: dict[str, _RouterExecutorAdapter] = {}
        if self.requires_execution_grant:
            custom_executor_adapters = {
                binding.action_type: _RouterExecutorAdapter(
                    binding.executor,
                    self.__transport_token,
                )
                for binding in executor_bindings
            }
            # kali_tool은 RouterAuthorizedExecutor(확장 executor)이다. mobile executor와
            # 동일하게 router 소유 adapter를 통해서만 실행되어야 하며, 절대 직접
            # _bind_transport_authority로 bind하지 않는다(확장 executor의
            # _bind_transport_authority는 계약상 항상 거부한다).
            if self.kali_executor is not None and "kali_tool" in bindings:
                custom_executor_adapters["kali_tool"] = _RouterExecutorAdapter(
                    self.kali_executor,
                    self.__transport_token,
                )
            self.http_executor._bind_transport_authority(self.__transport_token)
            if self.shell_executor is not None:
                self.shell_executor._bind_transport_authority(self.__transport_token)
        self._executor_bindings = MappingProxyType(bindings)
        self.__custom_executor_adapters = MappingProxyType(custom_executor_adapters)

    def _http_authorization(
        self,
        action: ActionProposal,
        approval_request_id: str | None,
        transport_token: object | None,
    ) -> HttpExecutionAuthorization:
        return HttpExecutionAuthorization(
            approval_request_id=approval_request_id or "",
            request_fingerprint=action.http_fingerprint(),
            transport_token=transport_token,
        )

    def _shell_authorization(
        self,
        action: ActionProposal,
        approval_request_id: str | None,
        transport_token: object | None,
    ) -> ShellExecutionAuthorization:
        del approval_request_id
        if transport_token is None:
            raise RuntimeError("shell transport authorization requires a token")
        return ShellExecutionAuthorization(
            action_fingerprint=action.typed_payload_digest(),
            transport_token=transport_token,
        )

    def _kali_authorization(
        self,
        action: ActionProposal,
        approval_request_id: str | None,
        transport_token: object | None,
    ) -> object:
        # kali_tool은 router 소유 adapter를 통해 실행되고, adapter가 transport
        # token을 직접 공급한다. 따라서 이 factory는 action이 실행 적격임을 알리는
        # non-None 마커만 돌려주면 된다(mobile executor_bindings와 동일한 계약).
        del action, approval_request_id, transport_token
        return object()

    def execute(
        self,
        action: Any,
        *,
        authorization: HttpExecutionAuthorization | None = None,
        execution_grant: ExecutionGrant | None = None,
    ) -> Any:
        """Action을 받아서 적절한 Executor로 라우팅하고 실행 결과를 반환한다.

        action.action_type이 "http_request"이면 self.http_executor.execute(action)을
        호출한다. action_type이 "shell_command"이고 다음 조건을 모두
        만족하면 self.shell_executor.execute(action)으로 라우팅한다:
        - self.execution_mode == CONTAINER_EXECUTION_MODE
        - self.shell_executor가 None이 아님
        그 외에는 지원하지 않는다는 내용의 error result를 반환한다.
        """
        submitted_action = action
        inspected_grant = None
        if self.__execution_grant_issuer is not None:
            if execution_grant is None:
                return _empty_execution_result(
                    method=getattr(action, "method", ""),
                    url=getattr(action, "url", ""),
                    error_message="validated execution grant required",
                )
            inspected_grant = self.__execution_grant_issuer.inspect(
                execution_grant, action
            )
            if inspected_grant is None:
                return _empty_execution_result(
                    method=getattr(action, "method", ""),
                    url=getattr(action, "url", ""),
                    error_message="invalid or reused execution grant",
                )
            if authorization is not None and (
                authorization.approval_request_id
                != inspected_grant.approval_request_id
                or authorization.request_fingerprint != action.http_fingerprint()
            ):
                return _empty_execution_result(
                    method=getattr(action, "method", ""),
                    url=getattr(action, "url", ""),
                    error_message="execution grant approval binding mismatch",
                )
            action = inspected_grant.action
            bound_approval_request_id = inspected_grant.approval_request_id
        else:
            bound_approval_request_id = (
                authorization.approval_request_id
                if authorization is not None
                else None
            )

        if isinstance(action, ActionEnvelope):
            try:
                action.validate()
                action = ActionProposal.from_envelope(action)
            except (TypeError, ValueError) as exc:
                return _empty_execution_result(
                    method=getattr(action.payload, "method", ""),
                    url=getattr(action.payload, "url", ""),
                    error_message=str(exc),
                )

        action_type = getattr(action, "action_type", None)
        method = getattr(action, "method", "")
        url = getattr(action, "url", "")

        binding = self._executor_bindings.get(action_type)
        if binding is not None:
            if not self.requires_execution_grant and authorization is None:
                return binding.executor.execute(action)
            custom_executor_adapter = self.__custom_executor_adapters.get(action_type)
            if custom_executor_adapter is not None:
                factory_authorization = binding.authorization_factory(
                    action,
                    bound_approval_request_id,
                    None,
                )
                if factory_authorization is None:
                    return _empty_execution_result(
                        method=method,
                        url=url,
                        error_message="executor transport authorization unavailable",
                    )
                transport_authorization = (
                    self.__transport_token if self.requires_execution_grant else None
                )
                executor = custom_executor_adapter
            else:
                transport_authorization = binding.authorization_factory(
                    action,
                    bound_approval_request_id,
                    self.__transport_token if self.requires_execution_grant else None,
                )
                if (
                    action_type == "http_request"
                    and authorization is not None
                    and authorization.response_secret_extraction is not None
                ):
                    transport_authorization = replace(
                        transport_authorization,
                        response_secret_extraction=(
                            authorization.response_secret_extraction
                        ),
                    )
                executor = binding.executor
            if self.requires_execution_grant and transport_authorization is None:
                return _empty_execution_result(
                    method=method,
                    url=url,
                    error_message="executor transport authorization unavailable",
                )
            if self.requires_execution_grant:
                claimed_grant = self.__execution_grant_issuer.claim(
                    execution_grant,
                    submitted_action,
                )
                if claimed_grant is None:
                    return _empty_execution_result(
                        method=method,
                        url=url,
                        error_message="invalid or reused execution grant",
                    )
                action = claimed_grant.action
            if transport_authorization is None:
                return executor.execute(action)
            return executor.execute(
                action,
                authorization=transport_authorization,
            )

        if action_type in SCHEMA_VALID_BUT_EXECUTOR_UNAVAILABLE:
            return _empty_execution_result(
                method=method,
                url=url,
                error_message=(
                    f"action_type {action_type!r}은(는) schema상 유효하지만, "
                    "이 action_type을 위한 Executor가 아직 구현되지 않았습니다 "
                    "(executor unavailable)."
                ),
            )

        return _empty_execution_result(
            method=method,
            url=url,
            error_message=f"Unsupported action_type: {action_type!r}",
        )
