"""에이전트의 현재 상황판(State)을 정의하는 모듈.

이 파일은 데이터 구조와 State 조작 메서드만 가진다.
Planner, Restraint Engine 등 다른 컴포넌트의 로직은 여기에 두지 않는다.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, ClassVar
from urllib.parse import parse_qsl, urlencode, urlsplit

from tempera.decision.models import DecisionRecord
from tempera.evidence.response_diff import (
    HttpResponseSummary,
    compare_response_summaries,
    response_baseline_key,
)
from tempera.hitl.approval_workflow import ApprovalRequest
from tempera.scope.models import HttpScopeRule
from tempera.state.action_envelope import (
    ActionEnvelope,
    FileWritePayload,
    KaliToolPayload,
    MobileApplicationProfilePayload,
    MobileDeviceBaselinePayload,
    ShellCommandPayload,
)
from tempera.state.http_action import HttpActionPayload
from tempera.state.operation import OperationPlan
from tempera.state.surface import (
    EndpointMetadata,
    EndpointParameter,
    SurfaceCandidate,
    classify_surface,
)
from tempera.state.surface_expansion import (
    SurfaceExpansionCandidate,
    endpoint_discovery_identity,
    expansion_candidate_to_surface,
    same_origin,
)
from tempera.state.web_url import (
    HttpActionIdentity,
    format_http_action_identity,
    web_url_without_query_values,
)
from tempera.validator.finding_validator import EvidenceFinding
from tempera.validator.open_ended_finding_validator import OpenEndedEvidenceFinding


@dataclass
class Scope:
    """에이전트가 접근해도 되는 범위."""

    allowed_hosts: list[str]
    allowed_protocols: list[str]
    allowed_ports: list[int]
    destructive_actions: bool = False
    http_rules: list[HttpScopeRule] = field(default_factory=list)
    allowed_container_ids: list[str] = field(default_factory=list)
    enforce_roe: bool = True
    allow_read_query_value_variants: bool = False
    operator_include_urls: list[str] = field(default_factory=list)
    operator_exclude_urls: list[str] = field(default_factory=list)
    operator_forbidden: list[str] = field(default_factory=list)

    def allows(self, host: str, protocol: str, port: int) -> bool:
        """주어진 host/protocol/port가 Scope 안에 있는지 확인한다."""
        return (
            host in self.allowed_hosts
            and protocol in self.allowed_protocols
            and port in self.allowed_ports
        )


@dataclass
class Target:
    """사용자가 점검을 요청한 대상."""

    url: str

    def to_dict(self):
        return {"url": self.url}


@dataclass(frozen=True)
class InventoryTarget:
    """A local inventory identity. Deliberately has no URL."""

    identifier: str

    def to_dict(self):
        return {"kind": "vm", "identifier": self.identifier}


@dataclass
class ActionProposal:
    """Planner가 제안한 다음 행동. 아직 실행된 것이 아니다.

    Planner는 이 구조체만 만들고 직접 실행하지 않는다. 나중에 LLMPlanner가
    이 형식과 동일한 JSON을 반환하면 from_dict()로 그대로 받아들일 수 있도록
    validate()로 값의 형태를 명확히 검증한다.

    Multi-action Schema(이번 작업 지정 용어): action_type에 따라 서로 다른
    필드 조합을 쓴다. http_request는 method/url, shell_command는 command,
    file_write는 path/content를 쓴다. 세 action_type 모두 reason/risk/
    may_modify_state/action_id는 공통으로 쓴다. 기존 http_request 필드
    (method, url)는 하위 호환을 위해 그대로 두고, 새 필드만 선택적으로
    추가한다 -- 이번 단계는 "행동을 표현"하는 것까지만 하며, shell_command/
    file_write를 실제로 실행하는 Executor는 만들지 않는다.
    """

    method: str = ""  # 무슨 HTTP method를 쓸지(GET, POST 등). http_request 전용.
    url: str = ""  # 요청할 URL. http_request 전용.
    reason: str = ""  # 행동의 이유 (공통 필드)
    risk: str = "low" # 위험도 (공통 필드)
    may_modify_state: bool = False # 상태를 수정할 수 있는지 여부(서버상태를 바꿀 수 있는가?) (공통 필드)
    action_type: str = "http_request" # http_request / shell_command / file_write / mobile_device_baseline / mobile_app_profile
    action_id: str | None = None # Runtime이 부여하는 실행 추적 ID. 기본값은 None.
    command: str = ""  # shell_command 전용: 실행을 "제안"하는 명령 문자열. 실제 실행은 하지 않는다.
    path: str = ""  # file_write 전용: 쓰려는 파일 경로. 실제 쓰기는 하지 않는다.
    content: str = ""  # file_write 전용: 쓰려는 파일 내용. 실제 쓰기는 하지 않는다.
    container_id: str = ""  # shell_command를 실행할 Docker container id.
    device_ref: str = ""  # mobile_device_baseline 전용: opaque Android device reference.
    package_name: str = ""  # mobile_app_profile 전용: one approved Android package.
    tool_name: str = ""  # kali_tool 전용: 실행할 Kali 도구 이름 (nmap, ffuf 등).
    tool_args: str = ""  # kali_tool 전용: 도구에 전달할 인자 문자열.

    query: dict[str, str] = field(default_factory=dict)
    headers: dict[str, str] = field(default_factory=dict)
    body_kind: str = "none"
    body: Any = None
    session_ref: str | None = None
    auth_profile_fingerprint: str | None = None
    _logical_query_parameter_names: tuple[str, ...] = field(
        default_factory=tuple, repr=False, compare=False
    )
    _logical_body_parameter_names: tuple[str, ...] = field(
        default_factory=tuple, repr=False, compare=False
    )
    _logical_body_kind: str | None = field(default=None, repr=False, compare=False)

    ALLOWED_METHODS: ClassVar[tuple[str, ...]] = HttpActionPayload.ALLOWED_METHODS
    ALLOWED_HEADERS: ClassVar[frozenset[str]] = HttpActionPayload.ALLOWED_HEADERS
    SENSITIVE_KEYS: ClassVar[tuple[str, ...]] = HttpActionPayload.SENSITIVE_KEYS
    RUNTIME_SECRET_REF_PREFIX: ClassVar[str] = (
        HttpActionPayload.RUNTIME_SECRET_REF_PREFIX
    )
    ALLOWED_RISKS: ClassVar[tuple[str, ...]] = ActionEnvelope.ALLOWED_RISKS
    ALLOWED_ACTION_TYPES: ClassVar[tuple[str, ...]] = (
        "http_request",
        "shell_command",
        "file_write",
        "mobile_device_baseline",
        "mobile_app_profile",
        "kali_tool",
    )

    @property
    def payload(self) -> HttpActionPayload | ShellCommandPayload | FileWritePayload | MobileDeviceBaselinePayload | MobileApplicationProfilePayload | KaliToolPayload:
        """현재 flat compatibility fields를 canonical typed payload로 변환한다."""
        if self.action_type == "http_request":
            return HttpActionPayload(
                method=self.method,
                url=self.url,
                query=dict(self.query),
                headers=dict(self.headers),
                body_kind=self.body_kind,
                body=self.body,
                session_ref=self.session_ref,
                auth_profile_fingerprint=self.auth_profile_fingerprint,
                logical_query_parameter_names=self._logical_query_parameter_names,
                logical_body_parameter_names=self._logical_body_parameter_names,
                logical_body_kind=self._logical_body_kind,
            )
        if self.action_type == "shell_command":
            return ShellCommandPayload(
                command=self.command,
                container_id=self.container_id,
            )
        if self.action_type == "file_write":
            return FileWritePayload(path=self.path, content=self.content)
        if self.action_type == "mobile_device_baseline":
            return MobileDeviceBaselinePayload(device_ref=self.device_ref)
        if self.action_type == "mobile_app_profile":
            return MobileApplicationProfilePayload(
                device_ref=self.device_ref,
                package_name=self.package_name,
            )
        if self.action_type == "kali_tool":
            return KaliToolPayload(
                tool=self.tool_name,
                args=self.tool_args,
                container_id=self.container_id,
            )
        raise ValueError(f"허용되지 않은 action_type입니다: {self.action_type!r}")

    def to_envelope(self) -> ActionEnvelope:
        """Legacy flat proposal을 canonical typed envelope로 변환한다."""
        return ActionEnvelope(
            action_id=self.action_id,
            action_type=self.action_type,
            reason=self.reason,
            risk=self.risk,
            may_modify_state=self.may_modify_state,
            payload=self.payload,
        )

    @classmethod
    def from_envelope(cls, envelope: ActionEnvelope) -> ActionProposal:
        """Canonical envelope를 기존 runtime이 소비하는 flat adapter로 변환한다."""
        envelope.validate()
        common = {
            "action_id": envelope.action_id,
            "action_type": envelope.action_type,
            "reason": envelope.reason,
            "risk": envelope.risk,
            "may_modify_state": envelope.may_modify_state,
        }
        if isinstance(envelope.payload, HttpActionPayload):
            proposal = cls(
                **common,
                method=envelope.payload.method,
                url=envelope.payload.url,
                query=dict(envelope.payload.query),
                headers=dict(envelope.payload.headers),
                body_kind=envelope.payload.body_kind,
                body=envelope.payload.body,
                session_ref=envelope.payload.session_ref,
                auth_profile_fingerprint=envelope.payload.auth_profile_fingerprint,
            )
            proposal._logical_query_parameter_names = (
                envelope.payload.logical_query_parameter_names
            )
            proposal._logical_body_parameter_names = (
                envelope.payload.logical_body_parameter_names
            )
            proposal._logical_body_kind = envelope.payload.logical_body_kind
            return proposal
        if isinstance(envelope.payload, ShellCommandPayload):
            return cls(
                **common,
                command=envelope.payload.command,
                container_id=envelope.payload.container_id,
            )
        if isinstance(envelope.payload, FileWritePayload):
            return cls(
                **common,
                path=envelope.payload.path,
                content=envelope.payload.content,
            )
        if isinstance(envelope.payload, MobileDeviceBaselinePayload):
            return cls(**common, device_ref=envelope.payload.device_ref)
        if isinstance(envelope.payload, MobileApplicationProfilePayload):
            return cls(
                **common,
                device_ref=envelope.payload.device_ref,
                package_name=envelope.payload.package_name,
            )
        raise TypeError(f"지원하지 않는 payload 타입입니다: {type(envelope.payload)!r}")

    def validate(self) -> None:
        """필드 값이 올바른 형태인지 검증하고, 아니면 ValueError를 낸다.

        action_type에 따라 서로 다른 필드를 검증한다. 공통 필드
        (reason/risk/may_modify_state/action_id)는 action_type과 무관하게
        항상 검증한다.
        """
        self.to_envelope().validate()

    @classmethod
    def _sensitive_key(cls, key: str) -> bool:
        return HttpActionPayload._sensitive_key(key)

    @classmethod
    def _is_runtime_secret_ref(cls, value: Any) -> bool:
        return HttpActionPayload._is_runtime_secret_ref(value)

    def http_fingerprint(self) -> str:
        """승인에 묶을 비밀값 없는 HTTP 요청 식별자."""
        payload = self.payload
        if not isinstance(payload, HttpActionPayload):
            raise ValueError(  # noqa: TRY004 - invalid action contract uses ValueError.
                "HTTP fingerprint는 http_request에만 사용할 수 있습니다."
            )
        return payload.fingerprint()

    def typed_payload_digest(self) -> str:
        """Return a canonical digest for the action-specific typed payload."""
        self.validate()
        encoded = json.dumps(
            self.payload.to_dict(),
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    def approval_impact_ceiling(self) -> str:
        """Bind approval to the maximum declared effect of this action."""
        if self.risk == "high":
            return "high_risk"
        if self.may_modify_state:
            return "state_change"
        return "read_only"

    def logical_http_identity(self) -> HttpActionIdentity:
        """값이 아닌 method/URL/parameter shape/session 기반 중복 identity."""
        payload = self.payload
        if not isinstance(payload, HttpActionPayload):
            raise ValueError(  # noqa: TRY004 - invalid action contract uses ValueError.
                "logical HTTP identity는 http_request에만 사용할 수 있습니다."
            )
        return payload.logical_identity()


    def wire_body(self) -> bytes:
        """검증된 요청이 실제 wire에 전송할 canonical body bytes."""
        payload = self.payload
        if not isinstance(payload, HttpActionPayload):
            raise ValueError(  # noqa: TRY004 - invalid action contract uses ValueError.
                "wire body는 http_request에만 사용할 수 있습니다."
            )
        return payload.wire_body()

    def wire_body_hash(self) -> str:
        """승인·중복 판정에 사용하는 canonical wire body SHA-256."""
        payload = self.payload
        if not isinstance(payload, HttpActionPayload):
            raise ValueError(  # noqa: TRY004 - invalid action contract uses ValueError.
                "wire body hash는 http_request에만 사용할 수 있습니다."
            )
        return payload.wire_body_hash()


    def to_dict(self) -> dict[str, Any]:
        """Evidence 저장, Report, Debug 출력에서 재사용할 수 있는 dict로 변환한다.

        action_type과 무관하게 모든 필드를 항상 포함한다(round-trip을 위해).
        해당 action_type에서 쓰지 않는 필드는 기본값("")으로 남는다.
        """
        serialized = {
            "action_type": self.action_type,
            "method": self.method,
            "url": self.url,
            "reason": self.reason,
            "risk": self.risk,
            "may_modify_state": self.may_modify_state,
            "action_id": self.action_id,
            "command": self.command,
            "path": self.path,
            "content": self.content,
            "container_id": self.container_id,
            "query": dict(self.query),
            "headers": dict(self.headers),
            "body_kind": self.body_kind,
            "body": self.body,
            "session_ref": self.session_ref,
        }
        if self.auth_profile_fingerprint is not None:
            serialized["auth_profile_fingerprint"] = self.auth_profile_fingerprint
        if (
            self._logical_query_parameter_names
            or self._logical_body_parameter_names
            or self._logical_body_kind is not None
        ):
            serialized.update(
                {
                    "logical_query_parameter_names": list(
                        self._logical_query_parameter_names
                    ),
                    "logical_body_parameter_names": list(
                        self._logical_body_parameter_names
                    ),
                    "logical_body_kind": self._logical_body_kind,
                }
            )
        return serialized

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ActionProposal:
        """dict(예: LLMPlanner가 반환할 JSON)로부터 ActionProposal을 만든다.

        action_type별로 필요한 필드만 요구한다. method/risk가 주어지면
        정규화(대문자/소문자)한 뒤 validate()로 최종 검증한다. action_id/
        command/path/content는 선택 필드이며, 없으면 각각 None/""이다.
        """
        if "payload" in data:
            return cls.from_envelope(ActionEnvelope.from_dict(data))

        action_type = data.get("action_type", "http_request")
        if action_type == "http_request":
            unknown = set(data) - {
                "action_type", "method", "url", "reason", "risk", "may_modify_state",
                "action_id", "command", "path", "content", "container_id",
                "query", "headers", "body_kind", "body", "session_ref",
                "auth_profile_fingerprint",
            }
            if unknown:
                raise ValueError("지원하지 않는 HTTP 요청 필드가 있습니다.")

        required_fields_by_type: dict[str, tuple[str, ...]] = {
            "http_request": (
                "method", "url", "reason", "risk", "may_modify_state",
                "query", "headers", "body_kind", "body", "session_ref",
            ),
            "shell_command": ("command", "reason", "risk", "may_modify_state"),
            "file_write": ("path", "reason", "risk", "may_modify_state"),
        }
        # 알 수 없는 action_type은 공통 필드만 요구한다 -- 구체적인 오류는
        # validate()의 action_type 검사가 명확히 낸다.
        required_fields = required_fields_by_type.get(
            action_type, ("reason", "risk", "may_modify_state")
        )
        missing = [field_name for field_name in required_fields if field_name not in data]
        if missing:
            raise ValueError(f"ActionProposal에 필요한 필드가 누락되었습니다: {missing}")

        raw_method = data.get("method", "")
        action = cls(
            action_type=action_type,
            method=str(raw_method).upper() if raw_method else "",
            url=data.get("url", ""),
            reason=data["reason"],
            risk=str(data["risk"]).lower(),
            may_modify_state=data["may_modify_state"],
            action_id=data.get("action_id"),
            command=data.get("command", ""),
            path=data.get("path", ""),
            content=data.get("content", ""),
            container_id=data.get("container_id", ""),
            query=data.get("query", {}),
            headers=data.get("headers", {}),
            body_kind=data.get("body_kind", "none"),
            body=data.get("body"),
            session_ref=data.get("session_ref"),
            auth_profile_fingerprint=data.get("auth_profile_fingerprint"),
        )
        action.validate()
        return action

    @classmethod
    def from_serialized_dict(cls, data: dict[str, Any]) -> ActionProposal:
        """내부 저장 형식의 value-free logical identity 메타데이터를 복원한다."""
        metadata_keys = {
            "logical_query_parameter_names",
            "logical_body_parameter_names",
            "logical_body_kind",
        }
        payload = {key: value for key, value in data.items() if key not in metadata_keys}
        action = cls.from_dict(payload)

        def validated_names(field_name: str) -> tuple[str, ...]:
            raw_names = data.get(field_name, [])
            if not isinstance(raw_names, list):
                raise ValueError(  # noqa: TRY004 - persisted schema errors use ValueError.
                    f"{field_name}는 문자열 목록이어야 합니다."
                )
            if any(not isinstance(name, str) or not name for name in raw_names):
                raise ValueError(f"{field_name}에는 비어 있지 않은 문자열만 허용됩니다.")
            if len(set(raw_names)) != len(raw_names):
                raise ValueError(f"{field_name}에는 중복 이름을 허용하지 않습니다.")
            return tuple(raw_names)

        query_names = validated_names("logical_query_parameter_names")
        body_names = validated_names("logical_body_parameter_names")
        body_kind = data.get("logical_body_kind")
        if body_kind not in {None, "form", "json"}:
            raise ValueError("logical_body_kind는 form 또는 json이어야 합니다.")
        if bool(body_names) != (body_kind in {"form", "json"}):
            raise ValueError(
                "logical body parameter names와 logical_body_kind가 일치해야 합니다."
            )

        action._logical_query_parameter_names = query_names
        action._logical_body_parameter_names = body_names
        action._logical_body_kind = body_kind
        return action


@dataclass
class EvidenceRef:
    """State가 들고 있는 Evidence에 대한 참조(요약)."""

    event_id: str
    summary: str
    action_id: str | None = None
    workflow_id: str | None = None
    step_id: str | None = None
    parent_event_id: str | None = None
    session_ref: str | None = None
    principal_ref: str | None = None
    proposal_decision: str | None = None
    approval_request_id: str | None = None


@dataclass(frozen=True)
class AssistantTextRecord:
    """Bounded non-evidence model text retained for the next planner turn."""

    text: str
    original_length: int
    response_sha256: str
    model_turn: int


@dataclass
class AgentState:
    """에이전트의 현재 상황판.

    Target, Scope, Goal, Findings, Attempted Actions, Evidence refs를 가진다.
    observed_* / discovered_hints는 HTTP 실행 결과에서 뽑아낸 "작은 요약"으로,
    Planner(특히 LLMPlanner)가 다음 행동을 판단할 때 참고하는 단서다. Evidence
    JSON의 body_preview 같은 큰 원문은 여기 들어가지 않는다.
    """

    target: Target | InventoryTarget
    scope: Scope
    goal_description: str
    available_session_refs: list[str] = field(default_factory=list)
    findings: list[str] = field(default_factory=list)
    attempted_action_keys: set[str] = field(default_factory=set)
    # 성공적으로 완료된 kali_tool 실행의 action_key만 담는다(error 없고 exit_code==0).
    # Phase gate는 이 집합으로만 "coverage"를 판단한다 — 실패한 도구 호출은
    # coverage가 아니다(Decepticon 원칙). attempted_action_keys는 성공/실패 무관하게
    # 중복 차단용으로 그대로 유지한다.
    kali_successful_action_keys: set[str] = field(default_factory=set, repr=False)
    attempted_read_request_fingerprints: set[str] = field(
        default_factory=set, repr=False
    )
    attempted_actions: list[str] = field(default_factory=list)
    skipped_actions: list[dict[str, str]] = field(default_factory=list)
    rejected_actions: list[dict[str, str]] = field(default_factory=list)
    evidence_refs: list[EvidenceRef] = field(default_factory=list)
    execution_evidence_links: list[dict[str, str]] = field(default_factory=list)
    action_ids: list[str] = field(default_factory=list)
    observed_urls: list[str] = field(default_factory=list)
    observed_action_keys: set[str] = field(default_factory=set, repr=False)
    observed_status_codes: dict[str, int] = field(default_factory=dict)
    observed_content_types: dict[str, str] = field(default_factory=dict)
    observed_server_headers: dict[str, str] = field(default_factory=dict)
    discovered_hints: list[str] = field(default_factory=list)
    attack_surfaces: list[SurfaceCandidate] = field(default_factory=list)
    surface_expansion_candidates: list[SurfaceExpansionCandidate] = field(default_factory=list)
    evidence_findings: list[EvidenceFinding] = field(default_factory=list)
    approval_requests: list[ApprovalRequest] = field(default_factory=list)
    approval_decisions: list[DecisionRecord] = field(default_factory=list)
    decision_records: list[DecisionRecord] = field(default_factory=list)
    open_ended_evidence_findings: list[OpenEndedEvidenceFinding] = field(default_factory=list)
    response_baselines: dict[str, dict[str, Any]] = field(default_factory=dict)
    response_diffs: list[dict[str, Any]] = field(default_factory=list)
    request_budget: dict[str, Any] = field(default_factory=dict)
    assistant_text_records: list[AssistantTextRecord] = field(default_factory=list)
    graph_overview: dict[str, Any] = field(default_factory=dict)
    graph_query_results: list[dict[str, Any]] = field(default_factory=list)
    max_surface_expansion_candidates: int = 256
    max_surface_expansion_depth: int = 5
    surface_expansion_dropped_candidates: int = 0
    operation_plan: OperationPlan | None = None

    def action_key(self, action: ActionProposal) -> str:
        """Action을 중복 판단에 쓸 수 있는 고유 키로 변환한다.

        action_type이 "shell_command"이면 container_id + command 조합을
        키로 쓴다. HTTP 요청은 실제 query/body 값과 header 값을 제외한
        logical HTTP identity를 값 비노출 문자열로 직렬화한다. 승인·실행
        payload 무결성은 별도의 ``http_fingerprint()``가 계속 담당한다.
        """
        if action.action_type == "shell_command":
            return f"SHELL {action.container_id} {action.command}"
        if action.action_type == "kali_tool":
            return f"KALI {action.container_id} {action.tool_name} {action.tool_args}"
        if action.action_type == "http_request":
            return format_http_action_identity(action.logical_http_identity())
        return f"{action.method.upper()} {action.url}"

    def has_attempted(self, action: ActionProposal) -> bool:
        """실제로 실행된 적 있는 Action인지 확인한다.

        Duplicate 판단은 attempted_action_keys(실제 실행된 Action의 set)로
        빠르게 확인한다. SKIP되거나 사람이 거절해 실행되지 않은 Action은
        여기 포함되지 않으므로 duplicate로 취급되지 않는다.
        """
        if self._uses_value_sensitive_read_deduplication(action):
            # A GET/HEAD/OPTIONS request can safely vary an input value while
            # remaining read-only.  Keep the full value-sensitive fingerprint
            # in memory only; reports continue to expose the value-free key.
            return action.http_fingerprint() in self.attempted_read_request_fingerprints

        key = self.action_key(action)
        if key in self.attempted_action_keys:
            return True
        # 이전 버전이 저장하거나 fixture가 직접 구성한 단순 HTTP key를
        # migration 기간 동안 읽는다. 새 기록은 항상 logical key만 쓴다.
        if action.action_type == "http_request":
            legacy_key = f"{action.method.upper()} {action.url}"
            if legacy_key in self.attempted_action_keys:
                return True
        return False

    def has_observed(self, action: ActionProposal) -> bool:
        """동일 logical HTTP action의 실행 결과가 관측됐는지 확인한다."""
        if action.action_type != "http_request":
            return False
        key = self.action_key(action)
        if key in self.observed_action_keys:
            return True

        # 구버전/테스트 fixture가 observed_urls만 채운 경우 GET 관측으로
        # 제한해 하위 호환한다. POST 등 method/session/body 정보는 URL만으로
        # 복원할 수 없으므로 추정하지 않는다.
        if (
            action.method.upper() != "GET"
            or action.query
            or action.body_kind != "none"
            or action.body is not None
            or action.session_ref is not None
        ):
            return False
        for observed_url in self.observed_urls:
            observed = ActionProposal(
                method="GET",
                url=observed_url,
                reason="legacy observed URL",
                risk="low",
                may_modify_state=False,
            )
            try:
                if self.action_key(observed) == key:
                    return True
            except ValueError:
                continue
        return False

    def mark_attempted(self, action: ActionProposal) -> None:
        """실제 Executor가 실행한 Action만 기록한다.

        attempted_action_keys(set)는 빠른 중복 판단용이고,
        attempted_actions(list)는 실행 순서를 그대로 보존하는 출력/리포트용이다.
        """
        key = self.action_key(action)
        self.attempted_action_keys.add(key)
        self.attempted_actions.append(key)
        if self._uses_value_sensitive_read_deduplication(action):
            self.attempted_read_request_fingerprints.add(action.http_fingerprint())

    def _uses_value_sensitive_read_deduplication(self, action: ActionProposal) -> bool:
        """Return whether a read request has user-controlled query input.

        Parameter values remain redacted from persisted action keys.  This
        private, in-memory fingerprint only prevents a red-team assessment from
        treating distinct read-only probes of the same input as duplicates.
        """
        if not self.scope.allow_read_query_value_variants:
            return False
        if action.action_type != "http_request" or action.method not in {
            "GET", "HEAD", "OPTIONS",
        }:
            return False
        if action.query:
            return True
        return bool(parse_qsl(urlsplit(action.url).query, keep_blank_values=True))

    def mark_skipped(self, action: ActionProposal, reason: str) -> None:
        """Restraint Engine이 SKIP으로 판단한 Action을 기록한다."""
        self.skipped_actions.append({"action": self.action_key(action), "reason": reason})

    def mark_rejected(self, action: ActionProposal, reason: str) -> None:
        """ASK_HUMAN에서 사람이 거절한 Action을 기록한다."""
        self.rejected_actions.append({"action": self.action_key(action), "reason": reason})

    def has_rejected(self, action: ActionProposal) -> bool:
        """logical key와 구버전 HTTP key에서 거절 이력을 확인한다."""
        keys = {self.action_key(action)}
        if action.action_type == "http_request":
            keys.add(f"{action.method.upper()} {action.url}")
            if (
                action.method.upper() == "POST"
                or action.query
                or action.headers
                or action.body_kind != "none"
                or action.body is not None
                or action.session_ref is not None
            ):
                keys.add(
                    f"{action.method.upper()} {action.url} "
                    f"{action.http_fingerprint()}"
                )
        return any(entry.get("action") in keys for entry in self.rejected_actions)

    def add_finding(self, finding: str) -> None:
        """Validator 등이 확인한 Finding을 State에 추가한다."""
        self.findings.append(finding)

    def add_assistant_text(
        self,
        *,
        text: str,
        original_length: int,
        response_sha256: str,
        model_turn: int,
        max_chars: int,
    ) -> AssistantTextRecord:
        """Store one bounded text record without promoting it to evidence."""
        if max_chars <= 0:
            raise ValueError("max_chars must be a positive integer")
        bounded = text
        if len(bounded) > max_chars:
            head_chars = max_chars // 2
            tail_chars = max_chars - head_chars
            bounded = bounded[:head_chars] + bounded[-tail_chars:]
        record = AssistantTextRecord(
            text=bounded,
            original_length=original_length,
            response_sha256=response_sha256,
            model_turn=model_turn,
        )
        self.assistant_text_records.append(record)
        while (
            len(self.assistant_text_records) > 1
            and sum(len(item.text) for item in self.assistant_text_records) > max_chars
        ):
            self.assistant_text_records.pop(0)
        return record

    def add_graph_query_result(
        self,
        result: dict[str, Any],
        *,
        max_records: int = 10,
        max_chars: int = 12_000,
    ) -> None:
        """Retain only recent bounded read-only graph query results."""
        if max_records <= 0 or max_chars <= 0:
            raise ValueError("graph query result limits must be positive")
        safe_result = dict(result)
        if len(json.dumps(safe_result, ensure_ascii=False, default=str)) > max_chars:
            safe_result = {
                "query_name": safe_result.get("query_name"),
                "arguments": safe_result.get("arguments", {}),
                "error": "graph_query_result_exceeded_limit",
            }
        self.graph_query_results.append(safe_result)
        if len(self.graph_query_results) > max_records:
            del self.graph_query_results[:-max_records]
        while (
            len(self.graph_query_results) > 1
            and len(
                json.dumps(
                    self.graph_query_results,
                    ensure_ascii=False,
                    default=str,
                )
            )
            > max_chars
        ):
            self.graph_query_results.pop(0)

    def add_evidence_ref(
        self,
        event_id: str,
        summary: str,
        *,
        action_id: str | None = None,
        workflow_id: str | None = None,
        step_id: str | None = None,
        parent_event_id: str | None = None,
        session_ref: str | None = None,
        principal_ref: str | None = None,
        proposal_decision: str | None = None,
        approval_request_id: str | None = None,
    ) -> None:
        """Evidence Store가 저장한 Evidence에 대한 참조를 State에 추가한다."""
        self.evidence_refs.append(
            EvidenceRef(
                event_id=event_id,
                summary=summary,
                action_id=action_id,
                workflow_id=workflow_id,
                step_id=step_id,
                parent_event_id=parent_event_id,
                session_ref=session_ref,
                principal_ref=principal_ref,
                proposal_decision=proposal_decision,
                approval_request_id=approval_request_id,
            )
        )

    def add_evidence_finding(self, finding: EvidenceFinding) -> None:
        """Evidence-based Finding Validator(프로젝트 지정 용어)가 만든
        EvidenceFinding을 State에 추가한다.

        같은 evidence_event_id + finding_type 조합은 중복 추가하지
        않는다. 이 메서드는 새 요청을 만들거나 실행하지 않는다 —
        이미 계산된 finding을 기록할 뿐이다.
        """
        key = (finding.evidence_event_id, finding.finding_type)
        for existing in self.evidence_findings:
            if (existing.evidence_event_id, existing.finding_type) == key:
                return
        self.evidence_findings.append(finding)

    def add_open_ended_evidence_finding(self, finding: OpenEndedEvidenceFinding) -> None:
        """Open-ended Evidence-based Finding(프로젝트 지정 용어)을 State에 추가한다.

        같은 (url, finding_type) 조합은 중복 추가하지 않는다(첫 번째만
        유지). 실제 finding_id 부여와 중복 판단은
        `OpenEndedFindingRegistry`가 이미 마쳤다고 가정하지만, 이
        메서드에서도 방어적으로 한 번 더 확인한다. 이 메서드는 새
        요청을 만들거나 실행하지 않는다.
        """
        key = finding.dedup_key()
        for existing in self.open_ended_evidence_findings:
            if existing.dedup_key() == key:
                return
        self.open_ended_evidence_findings.append(finding)

    def set_surface_evidence_event_id(
        self,
        url: str,
        event_id: str,
        *,
        action: ActionProposal | None = None,
    ) -> None:
        """해당 url의 SurfaceCandidate(있다면)에 evidence_event_id를 연결한다.

        아직 evidence_event_id가 없는 경우에만 채운다. url에 해당하는
        surface가 없으면 아무 것도 하지 않는다.
        """
        canonical_url = web_url_without_query_values(url)
        action_identity = (
            action.logical_http_identity()[:3] if action is not None else None
        )
        if action_identity is not None:
            for surface in self.attack_surfaces:
                if surface.evidence_event_id is not None:
                    continue
                if (
                    endpoint_discovery_identity(surface.url, surface.endpoint)[:3]
                    == action_identity
                ):
                    surface.evidence_event_id = event_id
                    return
            return
        for surface in self.attack_surfaces:
            if surface.url == canonical_url and surface.evidence_event_id is None:
                surface.evidence_event_id = event_id
                return

    def add_approval_request(self, request: ApprovalRequest) -> None:
        """HITL Approval Workflow(프로젝트 지정 용어)가 만든 ApprovalRequest를
        State에 추가한다.

        같은 request_id는 중복 추가하지 않는다. 이 메서드는 승인
        여부를 판단하지 않는다 — 이미 만들어진 요청을 기록할 뿐이다.
        """
        if any(existing.request_id == request.request_id for existing in self.approval_requests):
            return
        self.approval_requests.append(request)

    def add_approval_decision(self, decision: DecisionRecord) -> None:
        """사람(또는 승인 테스트 경로)이 내린 approval DecisionRecord를 추가한다.

        같은 request_id에 대한 결정은 최신 값으로 덮어쓴다(재승인/
        재거절 시나리오를 대비). 이 메서드는 어떤 실행도 하지 않는다.
        """
        self.approval_decisions = [
            existing
            for existing in self.approval_decisions
            if existing.request_id != decision.request_id
        ]
        self.approval_decisions.append(decision)
        self.add_decision_record(decision)

    def add_decision_record(self, decision: DecisionRecord) -> None:
        """Add one canonical decision without collapsing its policy stage."""
        if any(
            existing.decision_id == decision.decision_id
            for existing in self.decision_records
        ):
            return
        self.decision_records.append(decision)

    def pending_approval_requests(self) -> list[ApprovalRequest]:
        """아직 결정되지 않은(`pending`) approval request만 반환한다."""
        return [r for r in self.approval_requests if r.status == "pending"]

    def approved_approval_requests(self) -> list[ApprovalRequest]:
        """`approved` 상태인 approval request만 반환한다."""
        return [r for r in self.approval_requests if r.status == "approved"]

    def rejected_approval_requests(self) -> list[ApprovalRequest]:
        """`rejected` 상태인 approval request만 반환한다."""
        return [r for r in self.approval_requests if r.status == "rejected"]

    def update_from_http_result(self, action: ActionProposal, result: Any) -> None:
        """HTTP 실행 결과에서 다음 판단에 쓸 "작은 요약"만 뽑아 State에 반영한다.

        result는 tempera.executor.http_executor.HttpExecutionResult이지만,
        (agent_state.py <-> http_executor.py 순환 import를 피하기 위해)
        여기서는 구체 타입을 import하지 않고 duck typing으로 다룬다.
        body_preview 같은 큰 원문은 절대 State에 옮기지 않는다.
        """
        url = web_url_without_query_values(action.url)
        self.observed_action_keys.add(self.action_key(action))
        if url not in self.observed_urls:
            self.observed_urls.append(url)

        if result.error:
            self.discovered_hints.append(f"{url} 요청 실패: {result.error}")
            return

        response = result.response or {}

        response_summary = getattr(result, "response_summary", None)
        if isinstance(response_summary, HttpResponseSummary):
            baseline_key = response_baseline_key(action)
            baseline_value = self.response_baselines.get(baseline_key)
            if baseline_value is None:
                self.response_baselines[baseline_key] = response_summary.to_dict()
            else:
                baseline = HttpResponseSummary.from_dict(baseline_value)
                diff = compare_response_summaries(baseline, response_summary)
                if diff.changed_fields:
                    self.response_diffs.append(
                        {"baseline_key": baseline_key, **diff.to_dict()}
                    )

        status_code = response.get("status_code")
        if status_code is not None:
            self.observed_status_codes[url] = status_code

        content_type = response.get("content_type")
        if content_type:
            self.observed_content_types[url] = content_type
            hint = f"{url} returned {content_type}"
            if hint not in self.discovered_hints:
                self.discovered_hints.append(hint)

        server_header = self._extract_server_header(response.get("headers", {}))
        if server_header:
            self.observed_server_headers[url] = server_header
            hint = f"{url} exposed Server header: {server_header}"
            if hint not in self.discovered_hints:
                self.discovered_hints.append(hint)

        self._record_surface_candidate(url, status_code, action=action)

    def update_from_kali_tool_result(
        self, action: ActionProposal, result: Any
    ) -> None:
        """kali_tool 실행 결과에서 Planner가 쓸 짧은 힌트만 반영한다."""
        tool_name = getattr(action, "tool_name", "") or getattr(action, "tool", "")
        args = getattr(action, "tool_args", "") or getattr(action, "args", "")
        container_id = getattr(action, "container_id", "")
        label = f"kali_tool '{tool_name} {args}' (container={container_id})"

        if isinstance(result, dict):
            error = result.get("error")
            response = result.get("response") or {}
        else:
            error = getattr(result, "error", None)
            response = getattr(result, "response", None) or {}

        if error:
            self.discovered_hints.append(f"{label} 실행 실패: {error}")
            return

        exit_code = response.get("exit_code")
        hint = f"{label} -> exit_code={exit_code}"
        if hint not in self.discovered_hints:
            self.discovered_hints.append(hint)
        # 실제로 완료된(exit_code==0) 실행만 Phase gate의 coverage로 인정한다.
        # 실패(비정상 종료)는 시도는 되었으나 coverage로 치지 않는다.
        if exit_code == 0:
            self.kali_successful_action_keys.add(self.action_key(action))

    def update_from_shell_execution_result(
        self, action: ActionProposal, result: Any
    ) -> None:
        """container shell 실행 결과에서 다음 판단에 쓸 작은 요약만 반영한다.

        stdout/stderr 원문은 discovered_hints에 그대로 옮기지 않는다 --
        exit_code/성공 여부/오류 유무만 작은 힌트 문자열로 남긴다(Evidence
        JSON에는 stdout/stderr 전체가 저장되지만, State의 discovered_hints
        는 Planner가 다음 판단에 쓸 짧은 신호만 담는 자리이기 때문이다).

        `result`는 보통 ContainerShellExecutionResult(dataclass)이지만,
        ExecutorRouter가 executor unavailable 상황(예: Web Runtime에서
        shell_command가 EXECUTE로 판단되었는데도 shell_executor가 연결되지
        않은 경우)에는 plain dict(error/response 키를 가진)를 반환한다.
        이 메서드는 두 형태 모두 안전하게 처리한다 -- object면 속성으로,
        dict면 키로 error/response를 읽는다(duck typing, 예외를 던지지
        않는다).
        """
        command = getattr(action, "command", "")
        container_id = getattr(action, "container_id", "")
        label = f"shell_command '{command}' (container={container_id})"

        if isinstance(result, dict):
            error = result.get("error")
            response = result.get("response") or {}
        else:
            error = result.error
            response = result.response or {}

        if error:
            self.discovered_hints.append(f"{label} 실행 실패: {error}")
            return

        exit_code = response.get("exit_code")
        hint = f"{label} -> exit_code={exit_code}"
        if hint not in self.discovered_hints:
            self.discovered_hints.append(hint)

    def record_surface_expansion_candidates(
        self, candidates: list[SurfaceExpansionCandidate]
    ) -> None:
        """Response-driven Surface Expansion(프로젝트 지정 용어)이 추출한
        후보를 State에 기록한다.

        discovered_url 기준으로 중복을 제거한다. attack_surfaces로
        승격하는 것은 candidate.source_url과 candidate.discovered_url이
        same-origin(scheme+host+port)일 때만 허용한다 — off-origin
        링크(예: fonts.googleapis.com 같은 외부 CDN)는
        surface_expansion_candidates에는 남지만 attack_surfaces에는
        추가하지 않는다. 이 origin 검사는 Restraint Engine(프로젝트
        지정 용어)의 Scope 판단을 대체하지 않으며, 단지 noisy한 외부
        링크가 attack_surfaces를 어지럽히지 않도록 막는 좁은 필터일
        뿐이다. 이 메서드 자체는 새 요청을 만들거나 실행하지 않는다.
        """
        existing_keys = set()
        for existing_candidate in self.surface_expansion_candidates:
            try:
                existing_keys.add(existing_candidate.identity_key())
            except ValueError:
                continue
        existing_surface_keys = set()
        for existing_surface in self.attack_surfaces:
            try:
                existing_surface_keys.add(
                    endpoint_discovery_identity(
                        existing_surface.url, existing_surface.endpoint
                    )
                )
            except ValueError:
                continue
        for candidate in candidates:
            try:
                candidate.source_url = web_url_without_query_values(candidate.source_url)
                candidate.discovered_url = web_url_without_query_values(
                    candidate.discovered_url
                )
                candidate.path = urlsplit(candidate.discovered_url).path or "/"
            except ValueError:
                continue
            parent_depth = max(
                (
                    existing.discovery_depth
                    for existing in self.surface_expansion_candidates
                    if existing.discovered_url == candidate.source_url
                ),
                default=0,
            )
            candidate.discovery_depth = parent_depth + 1
            if candidate.discovery_depth > self.max_surface_expansion_depth:
                self.surface_expansion_dropped_candidates += 1
                continue
            if candidate.source_type == "http_redirect":
                parent_hops = max(
                    (
                        existing.redirect_hops
                        for existing in self.surface_expansion_candidates
                        if existing.discovered_url == candidate.source_url
                        and existing.source_type == "http_redirect"
                    ),
                    default=0,
                )
                candidate.redirect_hops = parent_hops + 1
                if candidate.discovered_url in self.observed_urls:
                    continue
            try:
                candidate_key = candidate.identity_key()
            except ValueError:
                continue
            if candidate_key in existing_keys:
                continue
            if (
                len(self.surface_expansion_candidates)
                >= self.max_surface_expansion_candidates
            ):
                self.surface_expansion_dropped_candidates += 1
                continue
            existing_keys.add(candidate_key)

            if same_origin(candidate.source_url, candidate.discovered_url):
                surface = expansion_candidate_to_surface(candidate)
                surface_key = endpoint_discovery_identity(surface.url, surface.endpoint)
                if surface_key not in existing_surface_keys:
                    self.attack_surfaces.append(surface)
                    existing_surface_keys.add(surface_key)
                candidate.promoted_to_surface = True

            self.surface_expansion_candidates.append(candidate)

    def _record_surface_candidate(
        self,
        url: str,
        status_code: int | None,
        *,
        action: ActionProposal | None = None,
    ) -> None:
        """관측된 응답을 바탕으로 SurfaceCandidate를 분류해 기록한다.

        url 기준으로 중복 추가하지 않는다. 실제 공격을 수행하지 않고,
        read-only 관찰 결과만 구조화한다.
        """
        query_parameter_names: list[str] = []
        classification_url = url
        if action is not None and action.action_type == "http_request":
            query_parameter_names.extend(
                name
                for name, _ in parse_qsl(
                    urlsplit(action.url).query, keep_blank_values=True
                )
                if name
            )
            query_parameter_names.extend(action.query)
            if query_parameter_names:
                classification_url = (
                    f"{url}?"
                    f"{urlencode({'parameter_names': ','.join(sorted(set(query_parameter_names)))})}"
                )

        candidate = classify_surface(classification_url, status_code)
        if candidate is None:
            return
        candidate.url = url
        candidate.path = urlsplit(url).path or "/"
        if action is not None and query_parameter_names:
            candidate.endpoint = EndpointMetadata(
                method=action.method,
                parameters=[
                    EndpointParameter(
                        name=name,
                        location="query",
                        value_present=True,
                    )
                    for name in sorted(query_parameter_names)
                ],
                discovery_source="http_observation",
            )
        try:
            candidate_key = endpoint_discovery_identity(
                candidate.url, candidate.endpoint
            )
        except ValueError:
            return
        for surface in self.attack_surfaces:
            try:
                existing_key = endpoint_discovery_identity(
                    surface.url, surface.endpoint
                )
            except ValueError:
                continue
            if existing_key == candidate_key:
                return
        self.attack_surfaces.append(candidate)

    def _extract_server_header(self, headers: dict[str, Any]) -> str | None:
        """Server(대소문자 무관) 헤더 값을 찾는다."""
        for key, value in headers.items():
            if key.lower() == "server":
                return value
        return None

    def to_dict(self) -> dict[str, Any]:
        """콘솔 출력이나 Report 작성을 위해 State를 dict로 변환한다."""
        return {
            **({"operation_plan": self.operation_plan.to_dict()} if self.operation_plan is not None else {}),
            "target": self.target.to_dict(),
            "scope": {
                "allowed_hosts": self.scope.allowed_hosts,
                "allowed_protocols": self.scope.allowed_protocols,
                "allowed_ports": self.scope.allowed_ports,
                "destructive_actions": self.scope.destructive_actions,
                "enforce_roe": self.scope.enforce_roe,
                "http_rules": [rule.to_dict() for rule in self.scope.http_rules],
                "allowed_container_ids": list(self.scope.allowed_container_ids),
                "operator_include_urls": list(self.scope.operator_include_urls),
                "operator_exclude_urls": list(self.scope.operator_exclude_urls),
                "operator_forbidden": list(self.scope.operator_forbidden),
            },
            "goal": self.goal_description,
            "available_session_refs": list(self.available_session_refs),
            "findings": list(self.findings),
            "attempted_actions": list(self.attempted_actions),
            "skipped_actions": list(self.skipped_actions),
            "rejected_actions": list(self.rejected_actions),
            "evidence_refs": [
                {
                    key: value
                    for key, value in {
                        "event_id": ref.event_id,
                        "summary": ref.summary,
                        "action_id": ref.action_id,
                        "workflow_id": ref.workflow_id,
                        "step_id": ref.step_id,
                        "parent_event_id": ref.parent_event_id,
                        "session_ref": ref.session_ref,
                        "principal_ref": ref.principal_ref,
                        "proposal_decision": ref.proposal_decision,
                        "approval_request_id": ref.approval_request_id,
                    }.items()
                    if value is not None
                }
                for ref in self.evidence_refs
            ],
            "execution_evidence_links": list(self.execution_evidence_links),
            "observed_urls": list(self.observed_urls),
            "observed_status_codes": dict(self.observed_status_codes),
            "observed_content_types": dict(self.observed_content_types),
            "observed_server_headers": dict(self.observed_server_headers),
            "discovered_hints": list(self.discovered_hints),
            "action_ids": list(self.action_ids),
            "attack_surfaces": [surface.to_dict() for surface in self.attack_surfaces],
            "surface_expansion_candidates": [
                candidate.to_dict() for candidate in self.surface_expansion_candidates
            ],
            "evidence_findings": [finding.to_dict() for finding in self.evidence_findings],
            "approval_requests": [request.to_dict() for request in self.approval_requests],
            "approval_decisions": [
                decision.to_dict() for decision in self.approval_decisions
            ],
            "decision_records": [
                decision.to_dict() for decision in self.decision_records
            ],
            "open_ended_evidence_findings": [
                finding.to_dict() for finding in self.open_ended_evidence_findings
            ],
            "response_baselines": dict(self.response_baselines),
            "response_diffs": list(self.response_diffs),
            "request_budget": dict(self.request_budget),
            "assistant_text_records": [
                {
                    "text": record.text,
                    "original_length": record.original_length,
                    "response_sha256": record.response_sha256,
                    "model_turn": record.model_turn,
                }
                for record in self.assistant_text_records
            ],
            "graph_overview": dict(self.graph_overview),
            "graph_query_results": list(self.graph_query_results),
            "surface_expansion_limits": {
                "max_candidates": self.max_surface_expansion_candidates,
                "max_depth": self.max_surface_expansion_depth,
                "accepted_candidates": len(self.surface_expansion_candidates),
                "dropped_candidates": self.surface_expansion_dropped_candidates,
            },
        }
