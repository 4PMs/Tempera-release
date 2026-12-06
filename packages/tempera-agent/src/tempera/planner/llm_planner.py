"""DeepSeek 또는 Ollama Provider를 사용해 다음 Action Proposal을 제안하는 LLMPlanner.

LLM은 절대 실행하지 않는다. LLM이 반환한 JSON은 ActionProposal.from_dict()로
변환되고 validate()를 통과해야만 이후 Restraint Engine으로 전달된다. 즉
LLMPlanner도 다른 Planner와 마찬가지로 "제안만 하는" 역할만 가진다.

Multi-provider Planner(프로젝트 지정 용어): 실제 모델 API 호출(transport)은
`tempera.agent.provider`의 Provider(DeepSeekProvider/OllamaProvider)가
담당한다. LLMPlanner는 provider를 선택하고, 동일한 system/user prompt와
function tools를 빌드한다. tool call이 없으면 provider가 반환한 raw text를
기존 Parser(`_parse_response()`)로 검증한다 -- provider가 바뀌어도 이
클래스의 인터페이스(`propose_next_action`)는 동일하게 유지된다.
"""
from __future__ import annotations

import json
import os
from typing import Any

from dotenv import load_dotenv

from tempera.evidence.planner_turn_audit_store import PlannerTurnAuditStore
from tempera.evidence.redaction import redact, redact_text, redact_url
from tempera.planner.compaction.compactor import (
    CompactedPlannerContext,
    ContextCompactionConfig,
    ContextCompactionError,
    PlannerContextCompactor,
)
from tempera.planner.compaction.summarizer import ContextSummarizer
from tempera.agent.provider import (
    DEEPSEEK_DEFAULT_MODEL,
    PlannerModelResponse,
    PlannerToolCall,
    build_planner_provider,
)
from tempera.planner.model_events import (
    ActionProposedEvent,
    AssistantTextEvent,
    CompletionEvent,
    EmptyResponseEvent,
    GraphQueryEvent,
    InvalidResponseEvent,
    ModelResponseEvent,
)
from tempera.planner.model_response import (
    model_response_json_type,
    normalize_model_response_text,
)
from tempera.planner.response_interpreter import PlannerResponseInterpreter
from tempera.state.agent_state import ActionProposal, AgentState
from tempera.runtime.config import DEFAULT_PLANNER_REQUEST_TIMEOUT_SECONDS

# 기존 코드/문서가 참조할 수 있는 이름을 그대로 유지한다(backward compat).
DEEPSEEK_CHAT_COMPLETIONS_URL = "https://api.deepseek.com/chat/completions"
DEFAULT_MODEL = DEEPSEEK_DEFAULT_MODEL
REQUEST_TIMEOUT_SECONDS = DEFAULT_PLANNER_REQUEST_TIMEOUT_SECONDS

SYSTEM_PROMPT = """너는 보안 검증 Agent의 Planner다.

핵심 원칙:
- State first: 새 행동을 제안하기 전에 사용자 메시지로 전달되는 현재 State
  (target/scope/goal/findings/attempted_actions/skipped_actions/rejected_actions/
  evidence_refs)를 먼저 고려하라.
- Scope 준수: allowed_hosts, allowed_protocols, allowed_ports를 벗어난 URL은
  절대 제안하지 마라.
- 중복 금지: attempted_actions, skipped_actions, rejected_actions에 이미 있는
  행동은 다시 제안하지 마라.
- read-only 우선: 같은 정보 이득을 얻을 수 있다면 GET 기반 read-only 행동을 우선하라.
- 승인 필요 행동: 목표 달성에 필요한 비파괴적 POST는 risk를 "medium" 또는 "high"로,
  may_modify_state를 true로 표시해 사람 승인 후보로 제안할 수 있다. 파괴적 행동은
  반드시 risk를 "high"로 표시하며 destructive_actions가 false이면 제안하지 마라.
- 충분하면 중단: 유의미한 read-only 행동이나 승인이 필요한 다음 행동이 없으면 빈 JSON 객체 {}를 반환하라.
- 추측 금지: 아직 응답으로 확인되지 않은 취약점이나 결과를 reason에서
  단정하지 마라. (예: "취약점이 있다" 같은 표현 금지, "확인이 필요하다" 정도로만 서술)

행동 선택 우선순위 (위에서부터 순서대로 판단):
1) 아직 확인하지 않은 read-only 기본 경로 (예: 대상 루트, robots.txt, security.txt 등)
2) 현재 findings/evidence_refs에서 자연스럽게 이어지는 read-only 확인
3) 목표 달성에 필요하고 Scope 안인 승인 필요 행동
4) 위 행동이 모두 더 이상 없으면 빈 JSON 객체 {}

너는 절대 실행하지 않는다. 실행 여부는 별도의 Restraint Engine이 판단한다.

응답 형식 (반드시 지켜라):
- 너는 최상위 JSON 객체 하나만 반환한다.
- JSON 배열, 문자열, 숫자, boolean은 반환하지 마라.
- 다음 Action이 있으면 ActionProposal JSON 객체를 반환하고, 없으면 빈 JSON 객체 {}를 반환한다.
- 허용 필드: method, url, reason, risk, may_modify_state, query, headers, body_kind, body, session_ref.
- 위 필드는 비어 있는 값이라도 모두 포함해야 한다.
- method는 "GET", "HEAD", "OPTIONS", "POST"만 가능하다. POST는 사람 승인이 필요하며
  영향에 따라 risk를 "medium" 또는 "high"로 표시해야 한다.
- 인증정보/쿠키/토큰 원문을 쓰지 말고 session_ref만 사용하라.
- risk는 "low", "medium", "high" 중 하나여야 한다.
- may_modify_state는 boolean(true/false)이어야 한다.
- 상태 변경 가능성이 있는 요청은 may_modify_state를 true로 표시하라. 비파괴적 POST는
  risk="medium"으로 제안할 수 있지만, 파괴적 행동은 risk="high"이며
  destructive_actions가 false이면 제안하지 마라.

ActionProposal JSON 예시:
{
  "method": "GET",
  "url": "https://example.com/robots.txt",
  "reason": "robots.txt를 읽기 전용으로 확인해 공개 경로 단서를 확인한다.",
  "risk": "low",
  "may_modify_state": false,
  "query": {},
  "headers": {},
  "body_kind": "none",
  "body": null,
  "session_ref": null
}

더 이상 제안할 행동이 없으면 정확히 다음 값만 반환하라:
{}

금지사항:
- JSON 밖의 설명 문장을 출력하지 마라.
- 마크다운 코드블록(```json 등)으로 감싸지 마라.
- 이미 시도(attempted_actions)했거나 스킵(skipped_actions)되었거나
  거절(rejected_actions)된 행동을 다시 제안하지 마라.
- Scope(allowed_hosts/allowed_protocols/allowed_ports) 밖의 URL을 제안하지 마라.
- destructive_actions가 false인데 상태 변경 행동을 안전하다고 표시하지 마라.
- 응답으로 확인되지 않은 취약점의 존재를 단정하지 마라.
"""

AUTONOMOUS_SYSTEM_PROMPT = """너는 허가된 대상에서 목표를 자율적으로 수행하는 보안 검증 Agent의 Planner다.

핵심 원칙:
- State first: 현재 target/scope/goal/evidence/history를 먼저 고려하라.
- Scope 준수: allowed_hosts, allowed_protocols, allowed_ports 밖의 URL은 제안하지 마라.
- 중복 금지: 이미 시도했거나 실패가 확정된 동일 행동을 반복하지 마라.
- 별도 ROE가 제공되지 않았으므로 target scope 내부 행동에 HITL 승인을 요구하지 마라.
- 상태 변경이 필요하면 회피하지 말고 정확한 risk와 may_modify_state를 표시해 제안하라.
- 관측되지 않은 결과를 성공했다고 단정하지 마라.
- 더 이상 유의미한 행동이 없으면 빈 JSON 객체 {}를 반환하라.

너는 실행하지 않고 다음 행동 하나만 제안한다. 실행 Runtime은 target scope와
실행 환경 격리를 독립적으로 다시 검사한다.

응답 형식:
- 최상위 JSON 객체 하나 또는 빈 JSON 객체 {}만 반환한다.
- 허용 필드: method, url, reason, risk, may_modify_state, query, headers, body_kind, body, session_ref.
- 위 필드는 모두 포함한다.
- method는 "GET", "HEAD", "OPTIONS", "POST"만 가능하다.
- 인증정보 원문 대신 session_ref를 사용한다.
- risk는 "low", "medium", "high" 중 하나다.
- may_modify_state는 boolean이다.
- JSON 밖 설명이나 마크다운 코드블록을 출력하지 마라.
"""

# Planner Action Space(이번 작업 지정 용어): LLMPlanner가 제안할 수 있는
# action_type 전체 집합을 여기서 하나로 관리한다. 기존 일반 웹 Agent
# Runtime은 반드시 아래 기본값(http_request만)을 그대로 쓴다.
DEFAULT_ALLOWED_ACTION_TYPES: tuple[str, ...] = ("http_request",)

# action_type별로 Planner prompt에 노출할 schema 설명/예시. 공통 필드
# (reason/risk/may_modify_state)는 모든 블록에 공통으로 들어간다. 이 블록은
# allowed_action_types에 포함된 action_type만 선택적으로 조립된다 --
# 허용되지 않은 action_type의 설명은 prompt에 절대 등장하지 않는다.
_ACTION_TYPE_SCHEMA_BLOCKS: dict[str, str] = {
    "http_request": """- action_type "http_request": HTTP 요청을 제안한다.
  허용 필드: action_type, method, url, reason, risk, may_modify_state, query, headers, body_kind, body, session_ref
  모든 필드는 비어 있는 값이라도 반드시 포함한다.
  method는 "GET", "HEAD", "OPTIONS", "POST"만 가능하다. POST는 승인 필요. 인증정보 원문 금지. url은 http:// 또는 https://로 시작해야 한다.
  예시:
  {
    "action_type": "http_request",
    "method": "GET",
    "url": "https://example.test/health",
    "reason": "현재 상태 확인",
    "risk": "low",
    "may_modify_state": false,
    "query": {},
    "headers": {},
    "body_kind": "none",
    "body": null,
    "session_ref": null
  }""",
    "shell_command": """- action_type "shell_command": 명시된 container 내부에서 실행을
  제안하는 명령 하나를 표현한다. 실행 여부는 별도의 Restraint Engine과
  ContainerShellExecutor가 판단한다.
  허용 필드: action_type, command, container_id, reason, risk, may_modify_state
  예시:
  {
    "action_type": "shell_command",
    "command": "<command>",
    "container_id": "<authorized container id>",
    "reason": "목표 달성을 위해 필요한 다음 sandbox 행동",
    "risk": "low|medium|high",
    "may_modify_state": true|false
  }""",
    "file_write": """- action_type "file_write": sandbox 내부 파일에 쓰기를 "제안"하는
  행동 하나를 표현한다. 이 JSON을 반환해도 실제로 파일이 쓰이지 않는다 --
  실행 여부는 별도의 Restraint Engine/Executor가 판단하며, 현재는
  file_write를 실제로 실행하는 Executor 자체가 없다.
  허용 필드: action_type, path, content, reason, risk, may_modify_state
  예시:
  {
    "action_type": "file_write",
    "path": "<sandbox path>",
    "content": "<content>",
    "reason": "목표 달성을 위해 필요한 파일 상태 변경",
    "risk": "low|medium|high",
    "may_modify_state": true
  }""",
}

# 여러 action_type이 허용될 때 prompt에 노출하는 순서를 고정한다
# (provider별로 결과가 달라지지 않도록 결정적인 순서를 보장).
_ACTION_TYPE_ORDER: tuple[str, ...] = ("http_request", "shell_command", "file_write")

_COMMON_TOOL_PROPERTIES: dict[str, Any] = {
    "reason": {"type": "string"},
    "risk": {"type": "string", "enum": ["low", "medium", "high"]},
    "may_modify_state": {"type": "boolean"},
    "planner_referenced_fact_ids": {
        "type": "array",
        "items": {"type": "string", "minLength": 1, "maxLength": 128},
        "maxItems": 20,
        "uniqueItems": True,
    },
}

_ACTION_TOOL_SCHEMAS: dict[str, tuple[str, dict[str, Any]]] = {
    "http_request": (
        "propose_http_request",
        {
            "type": "object",
            "properties": {
                **_COMMON_TOOL_PROPERTIES,
                "method": {
                    "type": "string",
                    "enum": ["GET", "HEAD", "OPTIONS", "POST"],
                },
                "url": {"type": "string"},
                "query": {"type": "object", "additionalProperties": {"type": "string"}},
                "headers": {"type": "object", "additionalProperties": {"type": "string"}},
                "body_kind": {"type": "string"},
                "body": {},
                "session_ref": {
                    "anyOf": [{"type": "string"}, {"type": "null"}]
                },
            },
            "required": [
                "method",
                "url",
                "reason",
                "risk",
                "may_modify_state",
                "query",
                "headers",
                "body_kind",
                "body",
                "session_ref",
            ],
            "additionalProperties": False,
        },
    ),
    "shell_command": (
        "propose_shell_command",
        {
            "type": "object",
            "properties": {
                **_COMMON_TOOL_PROPERTIES,
                "command": {"type": "string"},
                "container_id": {"type": "string"},
            },
            "required": [
                "command",
                "container_id",
                "reason",
                "risk",
                "may_modify_state",
            ],
            "additionalProperties": False,
        },
    ),
    "file_write": (
        "propose_file_write",
        {
            "type": "object",
            "properties": {
                **_COMMON_TOOL_PROPERTIES,
                "path": {"type": "string"},
                "content": {"type": "string"},
            },
            "required": [
                "path",
                "content",
                "reason",
                "risk",
                "may_modify_state",
            ],
            "additionalProperties": False,
        },
    ),
}

_TOOL_ACTION_TYPES = {
    tool_name: action_type
    for action_type, (tool_name, _) in _ACTION_TOOL_SCHEMAS.items()
}

_GRAPH_QUERY_TOOLS: tuple[dict[str, Any], ...] = (
    {
        "name": "graph_overview",
        "description": "현재 run graph의 bounded overview를 조회한다.",
        "parameters": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "node_detail",
        "description": "Graph node 하나와 직접 연결된 edge를 조회한다.",
        "parameters": {
            "type": "object",
            "properties": {
                "node_id": {"type": "string", "minLength": 1, "maxLength": 128}
            },
            "required": ["node_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "list_facts",
        "description": "현재 run의 검증된 Fact node를 조회한다.",
        "parameters": {
            "type": "object",
            "properties": {
                "fact_type": {"type": "string", "minLength": 1, "maxLength": 128},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "trace_path",
        "description": "Graph node 주변의 bounded causal path를 조회한다.",
        "parameters": {
            "type": "object",
            "properties": {
                "node_id": {"type": "string", "minLength": 1, "maxLength": 128},
                "direction": {
                    "type": "string",
                    "enum": ["incoming", "outgoing", "both"],
                },
                "max_depth": {"type": "integer", "minimum": 1, "maximum": 5},
            },
            "required": ["node_id"],
            "additionalProperties": False,
        },
    },
)


def _build_planner_tools(allowed_action_types: tuple[str, ...]) -> list[dict[str, Any]]:
    """Build provider-neutral function tools for the active Planner Action Space."""
    tools = []
    for action_type in _ACTION_TYPE_ORDER:
        if action_type not in allowed_action_types:
            continue
        tool_name, parameters = _ACTION_TOOL_SCHEMAS[action_type]
        tools.append(
            {
                "type": "function",
                "function": {
                    "name": tool_name,
                    "description": f"{action_type} ActionProposal 하나를 제안한다.",
                    "parameters": parameters,
                },
            }
        )
    for query_tool in _GRAPH_QUERY_TOOLS:
        tools.append({"type": "function", "function": query_tool})
    tools.append(
        {
            "type": "function",
            "function": {
                "name": "finish_planning",
                "description": "더 이상 제안할 유의미한 행동이 없을 때 호출한다.",
                "parameters": {
                    "type": "object",
                    "properties": {"reason": {"type": "string"}},
                    "additionalProperties": False,
                },
            },
        }
    )
    return tools


def _build_system_prompt(
    allowed_action_types: tuple[str, ...], *, enforce_roe: bool = True
) -> str:
    """allowed_action_types에 맞춰 system prompt를 만든다.

    allowed_action_types가 기본값(http_request만)이면 기존 SYSTEM_PROMPT를
    글자 그대로 반환한다 -- 기존 일반 웹 PolicyGate/테스트는 이 분기를
    타므로 동작이 전혀 바뀌지 않는다. 그 외의 경우에만 action_type별 schema
    블록을 조립한 확장 prompt를 만든다.
    """
    if tuple(allowed_action_types) == DEFAULT_ALLOWED_ACTION_TYPES:
        return SYSTEM_PROMPT if enforce_roe else AUTONOMOUS_SYSTEM_PROMPT

    ordered_types = [t for t in _ACTION_TYPE_ORDER if t in allowed_action_types]
    schema_blocks = "\n\n".join(_ACTION_TYPE_SCHEMA_BLOCKS[t] for t in ordered_types)
    if not enforce_roe:
        schema_blocks = schema_blocks.replace(
            "POST는 승인 필요. ",
            "POST는 target scope 내부에서 자율 실행 후보로 제안할 수 있다. ",
        )

    lines = [
        "너는 보안 검증 Agent의 Planner다.",
        "",
        "핵심 원칙:",
        "- State first: 새 행동을 제안하기 전에 사용자 메시지로 전달되는 현재 State",
        "  (target/scope/goal/findings/attempted_actions/skipped_actions/rejected_actions/",
        "  evidence_refs)를 먼저 고려하라.",
        "- Scope 준수: allowed_hosts, allowed_protocols, allowed_ports를 벗어난 URL은",
        "  절대 제안하지 마라(http_request에만 해당).",
        "- 중복 금지: attempted_actions, skipped_actions, rejected_actions에 이미 있는",
        "  행동은 다시 제안하지 마라.",
        "- 위험 행동 표시: 상태를 변경할 가능성이 있는 행동은 반드시 risk를 적절히",
        "  표시하고(최소 \"medium\"), may_modify_state를 true로 표시하라.",
        "- 충분하면 중단: 더 이상 유의미한 행동이 없으면 빈 JSON 객체 {}를 반환하라.",
        "- 추측 금지: 아직 확인되지 않은 결과를 reason에서 단정하지 마라.",
        "",
        "너는 절대 실행하지 않는다. 실행 여부는 PolicyGate가",
        "ScopeGuard와 Restraint Engine을 통해 판단한다.",
        "",
        "응답 형식 (반드시 지켜라):",
        "- 너는 최상위 JSON 객체 하나만 반환한다.",
        "- JSON 배열, 문자열, 숫자, boolean은 반환하지 마라.",
        "- 다음 Action이 없으면 빈 JSON 객체 {}를 반환한다.",
        f"- 이번 환경에서 제안 가능한 action_type은 다음 중 하나뿐이다: {list(ordered_types)}",
        "- 위 목록에 없는 action_type은 절대 제안하지 마라.",
        "",
        schema_blocks,
        "",
        "더 이상 제안할 행동이 없으면 정확히 다음 값만 반환하라:",
        "{}",
        "",
        "금지사항:",
        "- JSON 밖의 설명 문장을 출력하지 마라.",
        "- 마크다운 코드블록(```json 등)으로 감싸지 마라.",
        "- 이미 시도(attempted_actions)했거나 스킵(skipped_actions)되었거나",
        "  거절(rejected_actions)된 행동을 다시 제안하지 마라.",
        "- 위에 나열되지 않은 action_type을 제안하지 마라.",
        "- 응답으로 확인되지 않은 결과를 단정하지 마라.",
    ]
    if not enforce_roe:
        lines.append(
            "- 별도 ROE가 제공되지 않았으므로 target scope 내부 행동에 HITL 승인을 요구하지 마라."
        )
    return "\n".join(lines)


def _strip_markdown_code_block(text: str) -> str:
    """Backward-compatible alias for shared planner response normalization."""
    return normalize_model_response_text(text)


def _load_api_key() -> str:
    """.env를 로드하고 DEEPSEEK_API_KEY를 읽는다. 없으면 ValueError를 낸다."""
    load_dotenv()
    api_key = os.environ.get("DEEPSEEK_API_KEY")
    if not api_key:
        raise ValueError(
            "DEEPSEEK_API_KEY가 설정되어 있지 않습니다. .env 파일에 DEEPSEEK_API_KEY를 넣어주세요."
        )
    return api_key


DEFAULT_PROVIDER = "deepseek"


class LLMPlanner:
    """Provider(DeepSeek/Ollama)를 통해 다음 ActionProposal을 제안하는 Planner.

    Multi-provider Planner(프로젝트 지정 용어): `provider` 인자로 어떤
    모델 API를 쓸지 선택한다. 기존 사용 방식(`LLMPlanner(model=...)`,
    provider 인자 생략)은 그대로 DeepSeek을 사용하므로 기존 동작/기존
    config(`planner.mode: llm`)는 regression 없이 유지된다.
    """

    def __init__(
        self,
        model: str | None = None,
        *,
        provider: str = DEFAULT_PROVIDER,
        base_url: str | None = None,
        timeout_seconds: int | None = None,
        allowed_action_types: tuple[str, ...] | list[str] | None = None,
        max_invalid_json_corrections: int = 1,
        assistant_text_context_chars: int = 4000,
        max_output_tokens: int = 2500,
        context_compaction_enabled: bool = True,
        context_compaction_trigger_chars: int = 40_000,
        context_compaction_keep_recent: int = 5,
        context_compaction_batch_size: int = 10,
        context_summary_max_input_chars: int = 100_000,
        context_summary_max_output_tokens: int = 1500,
    ):
        self.provider_name = (provider or DEFAULT_PROVIDER).strip().lower()
        self._turn_audit_store: PlannerTurnAuditStore | None = None
        if (
            isinstance(max_invalid_json_corrections, bool)
            or not isinstance(max_invalid_json_corrections, int)
            or max_invalid_json_corrections < 0
        ):
            raise ValueError("max_invalid_json_corrections는 0 이상의 정수여야 합니다.")
        self.max_invalid_json_corrections = max_invalid_json_corrections
        if (
            isinstance(assistant_text_context_chars, bool)
            or not isinstance(assistant_text_context_chars, int)
            or assistant_text_context_chars <= 0
        ):
            raise ValueError("assistant_text_context_chars는 양의 정수여야 합니다.")
        self.assistant_text_context_chars = assistant_text_context_chars
        self._conversation_messages: list[dict[str, Any]] = []
        self._pending_tool_call_id: str | None = None
        self._pending_tool_name: str | None = None
        if isinstance(max_output_tokens, bool) or not isinstance(max_output_tokens, int):
            raise TypeError("max_output_tokens는 양의 정수여야 합니다.")
        if max_output_tokens <= 0:
            raise ValueError("max_output_tokens는 양의 정수여야 합니다.")
        self.max_output_tokens = max_output_tokens

        # Planner Action Space(이번 작업 지정 용어): 생략하면 반드시 기존
        # 기본값(http_request만)을 쓴다 -- 기존 일반 웹 PolicyGate의
        # 동작을 바꾸지 않기 위함이다.
        self.allowed_action_types: tuple[str, ...] = (
            tuple(allowed_action_types)
            if allowed_action_types is not None
            else DEFAULT_ALLOWED_ACTION_TYPES
        )
        self._response_interpreter = PlannerResponseInterpreter(
            allowed_action_types=self.allowed_action_types,
            action_tool_types=_TOOL_ACTION_TYPES,
        )

        if self.provider_name == "deepseek":
            # 기존 동작 보존: _load_api_key()가 DEEPSEEK_API_KEY를 읽고,
            # 없으면 ValueError를 낸다(provider 생성 전에 그대로 유지).
            self.model = model or DEFAULT_MODEL
            self.api_key = _load_api_key()
            self._provider = build_planner_provider(
                "deepseek",
                model=self.model,
                api_key=self.api_key,
                timeout_seconds=timeout_seconds,
            )
        else:
            self.api_key = None
            self._provider = build_planner_provider(
                self.provider_name,
                model=model,
                base_url=base_url,
                timeout_seconds=timeout_seconds,
            )
            self.model = self._provider.model

        self._context_compactor = PlannerContextCompactor(
            ContextCompactionConfig(
                enabled=context_compaction_enabled,
                trigger_chars=context_compaction_trigger_chars,
                keep_recent=context_compaction_keep_recent,
                batch_size=context_compaction_batch_size,
            )
        )
        self._context_summarizer = ContextSummarizer(
            self._provider,
            max_input_chars=context_summary_max_input_chars,
            max_output_tokens=context_summary_max_output_tokens,
        )

    def propose_next_event(
        self,
        state: AgentState,
        model_turn: int,
        *,
        action_step: int = 0,
        correction_error: str | None = None,
    ) -> ModelResponseEvent:
        """Return one semantic event for exactly one provider response."""
        native_history = callable(getattr(self._provider, "generate_messages", None))
        prompt = (
            self._build_prompt(state)
            if not native_history or not self._conversation_messages
            else ""
        )
        if correction_error is not None:
            prompt = (
                f"{prompt}\n\n"
                f"planner_correction_error: {correction_error}\n"
                "Runner feedback: the previous response did not produce a usable action. "
                "Call one provided function tool now; do not repeat analysis."
            )
            if self._conversation_messages:
                feedback = (
                    "[Runner feedback, not a new user task] Your previous response hit the "
                    "output limit before any tool call. Call one provided function tool "
                    "now without repeating analysis."
                    if correction_error == "model_output_truncated_without_tool_call"
                    else "[Runner feedback, not a new user task] The previous response was "
                    f"invalid: {correction_error}. Call one provided function tool now."
                )
                self._conversation_messages.append({
                    "role": "user",
                    "content": feedback,
                })
        model_response = self._call_model(
            prompt,
            enforce_roe=getattr(state.scope, "enforce_roe", True),
        )
        if not model_response.tool_calls and model_response.finish_reason == "length":
            event = InvalidResponseEvent("model_output_truncated_without_tool_call")
        else:
            # Toolless text with a normal finish(reason=stop/end_turn) used to be
            # treated as an authoritative CompletionEvent here, ending the episode
            # immediately with zero correction retries. A model response may
            # describe a next step, yet this path used to terminate the run.
            # The system prompt
            # already tells the model that genuine completion must go through the
            # dedicated `finish_planning` tool call (see _call_model's 응답 경로
            # instructions), so toolless text here is never an authoritative "done"
            # signal -- it is left as whatever `interpret()` already classified
            # (normally AssistantTextEvent), which PolicyGate._run() already
            # retries through its own bounded max_consecutive_text_turns/
            # max_total_text_turns budget before giving up with a distinct
            # "model_stalled" reason.
            event = self._response_interpreter.interpret(model_response)
        self._remember_model_response(model_response, event, model_turn)
        proposed_action = (
            event.action if isinstance(event, ActionProposedEvent) else None
        )
        assistant_text_context_length: int | None = None
        if isinstance(event, ActionProposedEvent):
            outcome = "proposed"
            error = None
            event_kind = "action"
            parse_path_override = None
            assistant_text_original_length = None
        elif isinstance(event, CompletionEvent):
            outcome = "no_action" if event.reason == "no_selected_action" else "completed"
            error = None
            event_kind = "completion"
            parse_path_override = (
                "content_no_action"
                if event.reason == "no_selected_action"
                else "tool_call" if model_response.tool_calls else "content_completion"
            )
            assistant_text_original_length = None
        elif isinstance(event, AssistantTextEvent):
            outcome = "assistant_text"
            error = None
            event_kind = "assistant_text"
            parse_path_override = "assistant_text"
            assistant_text_original_length = event.original_length
            assistant_text_context_length = min(
                len(
                    redact_text(
                        event.text,
                        getattr(state, "_known_secrets", ()),
                    )
                ),
                self.assistant_text_context_chars,
            )
        elif isinstance(event, GraphQueryEvent):
            outcome = "graph_query"
            error = None
            event_kind = "graph_query"
            parse_path_override = "tool_call"
            assistant_text_original_length = None
        elif isinstance(event, EmptyResponseEvent):
            outcome = "empty_response"
            error = None
            event_kind = "empty"
            parse_path_override = "empty_response"
            assistant_text_original_length = None
        else:
            outcome = "invalid_model_action"
            error = event.reason if isinstance(event, InvalidResponseEvent) else None
            event_kind = "invalid"
            parse_path_override = "invalid"
            assistant_text_original_length = None
        self._record_turn(
            state=state,
            step=model_turn,
            model_response=model_response,
            proposed_action=proposed_action,
            outcome=outcome,
            error=error,
            event_kind=event_kind,
            model_turn=model_turn,
            action_step=action_step,
            assistant_text_original_length=assistant_text_original_length,
            assistant_text_context_length=assistant_text_context_length,
            correction_requested=correction_error is not None,
            parse_path_override=parse_path_override,
        )
        return event

    def reset_conversation(self) -> None:
        """Start a new planner run without carrying messages from a previous run."""
        self._conversation_messages = []
        self._pending_tool_call_id = None
        self._pending_tool_name = None

    def record_tool_result(self, result: Any) -> None:
        """Pair the last proposed tool call with its actual execution outcome."""
        if self._pending_tool_call_id is None:
            return
        content = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, default=str)
        if len(content) > 12_000:
            content = content[:12_000] + "\n[tool result truncated in model context]"
        self._conversation_messages.append({
            "role": "tool",
            "tool_call_id": self._pending_tool_call_id,
            "tool_name": self._pending_tool_name,
            "content": content,
        })
        self._pending_tool_call_id = None
        self._pending_tool_name = None

    def _remember_model_response(
        self, response: PlannerModelResponse, event: ModelResponseEvent, model_turn: int,
    ) -> None:
        if not self._conversation_messages:
            return  # Legacy test providers do not support message history.
        if isinstance(event, (ActionProposedEvent, GraphQueryEvent)):
            if response.tool_calls:
                call = response.tool_calls[0]
                name, arguments = call.name, call.arguments
                call_id = call.call_id or f"planner_call_{model_turn}"
            else:
                if not isinstance(event, ActionProposedEvent):
                    return
                name, arguments = self._action_history_call(event)
                call_id = f"planner_call_{model_turn}"
            self._conversation_messages.append({
                "role": "assistant",
                "content": "",
                "tool_calls": [{
                    "id": call_id,
                    "type": "function",
                    "function": {"name": name, "arguments": arguments},
                }],
            })
            self._pending_tool_call_id = call_id
            self._pending_tool_name = name
        elif response.content and response.finish_reason != "length":
            self._conversation_messages.append({"role": "assistant", "content": response.content})
            if isinstance(event, AssistantTextEvent):
                self._conversation_messages.append({
                    "role": "user",
                    "content": "[Runner feedback, not a new user task] Call one provided function tool now without repeating analysis.",
                })

    def _action_history_call(self, event: ActionProposedEvent) -> tuple[str, Any]:
        names = {
            "http_request": "propose_http_request",
            "shell_command": "propose_shell_command",
            "file_write": "propose_file_write",
        }
        name = names[event.action.action_type]
        properties = next(
            tool["function"]["parameters"]["properties"]
            for tool in self._model_tools()
            if tool["function"]["name"] == name
        )
        return name, {
            key: value for key, value in event.action.to_dict().items()
            if key in properties
        }

    def propose_next_action(
        self, state: AgentState, step: int
    ) -> ActionProposal | None:
        """Provider를 호출해 다음 Action Proposal을 만든다."""
        base_prompt = self._build_prompt(state)
        correction_error: str | None = None
        for correction_attempt in range(self.max_invalid_json_corrections + 1):
            prompt = base_prompt
            if correction_error is not None:
                prompt = (
                    f"{base_prompt}\n\n"
                    f"planner_correction_error: {correction_error}\n"
                    "위 오류를 수정해 제공된 function tool 하나를 우선 호출하라. "
                    "tool call을 사용할 수 없다면 JSON object 또는 빈 JSON 객체 {}만 반환하라."
                )
            model_response = self._call_model(
                prompt,
                enforce_roe=getattr(state.scope, "enforce_roe", True),
                use_history=False,
            )
            try:
                action = self._parse_model_response(model_response)
            except (TypeError, ValueError) as exc:
                correction_error = redact_text(
                    f"{type(exc).__name__}: {exc}",
                    getattr(state, "_known_secrets", ()),
                )
                self._record_turn(
                    state=state,
                    step=step,
                    model_response=model_response,
                    proposed_action=None,
                    outcome="invalid_model_action",
                    error=correction_error,
                )
                if correction_attempt < self.max_invalid_json_corrections:
                    continue
                raise
            self._record_turn(
                state=state,
                step=step,
                model_response=model_response,
                proposed_action=action,
                outcome="no_action" if action is None else "proposed",
            )
            return action
        raise AssertionError("unreachable planner correction loop")

    def enable_turn_audit(
        self,
        artifact_dir: str,
        *,
        secret_provider=None,
        run_id: str | None = None,
    ) -> None:
        """Persist each model turn as redacted metadata under the run directory."""
        self._turn_audit_store = PlannerTurnAuditStore(
            artifact_dir=artifact_dir,
            secret_provider=secret_provider,
            run_id=run_id,
        )

    def _record_turn(
        self,
        *,
        state: AgentState,
        step: int,
        model_response: PlannerModelResponse,
        proposed_action: ActionProposal | None,
        outcome: str,
        error: str | None = None,
        event_kind: str = "legacy",
        model_turn: int | None = None,
        action_step: int | None = None,
        assistant_text_original_length: int | None = None,
        assistant_text_context_length: int | None = None,
        correction_requested: bool = False,
        parse_path_override: str | None = None,
    ) -> None:
        if self._turn_audit_store is None:
            return
        tool_call_count = len(model_response.tool_calls)
        selected_tool_call = (
            model_response.tool_calls[0] if tool_call_count == 1 else None
        )
        response_source = "tool_call" if tool_call_count else "content"
        audit_response = (
            model_response.raw_response
            if model_response.raw_response is not None
            else self._audit_response_material(model_response)
        )
        if parse_path_override is not None:
            parse_path = parse_path_override
        elif outcome == "invalid_model_action":
            parse_path = "invalid"
        elif tool_call_count:
            parse_path = "tool_call"
        elif model_response.content.strip().startswith("```"):
            parse_path = "content_fenced_json"
        else:
            parse_path = "content_json"
        self._turn_audit_store.record(
            step=step,
            provider=model_response.provider,
            model=model_response.model,
            raw_response=audit_response,
            performed_actions=state.attempted_actions,
            evidence_refs=state.evidence_refs,
            proposed_action=proposed_action,
            outcome=outcome,
            error=error,
            response_source=response_source,
            parse_path=parse_path,
            fallback_used=not tool_call_count,
            tool_call_count=tool_call_count,
            selected_tool_name=(
                selected_tool_call.name if selected_tool_call is not None else None
            ),
            tool_arguments_json_type=(
                self._tool_arguments_json_type(selected_tool_call.arguments)
                if selected_tool_call is not None
                else None
            ),
            event_kind=event_kind,
            model_turn=model_turn,
            action_step=action_step,
            assistant_text_original_length=assistant_text_original_length,
            assistant_text_context_length=assistant_text_context_length,
            correction_requested=correction_requested,
        )

    @staticmethod
    def _audit_response_material(response: PlannerModelResponse) -> str:
        if not response.tool_calls:
            return response.content
        return json.dumps(
            {
                "content": response.content,
                "tool_calls": [
                    {"name": call.name, "arguments": call.arguments}
                    for call in response.tool_calls
                ],
            },
            ensure_ascii=False,
            sort_keys=True,
            default=str,
        )

    @staticmethod
    def _tool_arguments_json_type(arguments: Any) -> str:
        if isinstance(arguments, str):
            return model_response_json_type(arguments)
        if arguments is None:
            return "null"
        if isinstance(arguments, bool):
            return "boolean"
        if isinstance(arguments, dict):
            return "object"
        if isinstance(arguments, list):
            return "array"
        if isinstance(arguments, (int, float)):
            return "number"
        return type(arguments).__name__

    def _build_prompt(self, state: AgentState) -> str:
        """LLM에게 전달할 현재 State 정보를 사람이 읽기 쉬운 형태로 만든다.

        state.to_dict()의 값을 그대로 쓰되, LLM이 각 항목의 의미를 놓치지
        않도록 필드 이름을 명시적으로 라벨링한다. 나중에 State가 커지면 이
        함수만 수정해서 필요한 정보만 압축해 전달할 수 있다.
        """
        known_secrets = getattr(state, "_known_secrets", ())
        state_dict = redact(state.to_dict(), known_secrets=known_secrets)

        raw_prompt = self._render_prompt(state, state_dict)
        try:
            compacted = self._context_compactor.project(
                state_dict,
                raw_prompt_chars=len(raw_prompt),
                summarizer=self._context_summarizer,
                known_secrets=tuple(known_secrets),
            )
        except ContextCompactionError:
            compacted = self._context_compactor.current_projection(state_dict)
        if compacted is None:
            return raw_prompt
        return self._render_prompt(state, state_dict, compacted=compacted)

    def _render_prompt(
        self,
        state: AgentState,
        state_dict: dict[str, Any],
        *,
        compacted: CompactedPlannerContext | None = None,
    ) -> str:
        """Render either the full State history or a compacted projection."""
        attempted_actions = (
            state_dict["attempted_actions"]
            if compacted is None
            else compacted.attempted_actions
        )
        skipped_actions = (
            state_dict["skipped_actions"] if compacted is None else compacted.skipped_actions
        )
        rejected_actions = (
            state_dict["rejected_actions"]
            if compacted is None
            else compacted.rejected_actions
        )
        evidence_refs = (
            state_dict["evidence_refs"] if compacted is None else compacted.evidence_refs
        )
        discovered_hints = (
            state_dict["discovered_hints"]
            if compacted is None
            else compacted.discovered_hints
        )

        lines = [
            "다음은 현재 Tempera-Agent의 State다. 이 정보를 바탕으로",
            "제공된 function tool을 우선 사용하라. tool call을 사용할 수 없다면",
            "시스템 프롬프트의 원칙에 따라 JSON object 또는 {}를 반환하라.",
            "",
            f"target_url: {redact_url(state.target.url, getattr(state, '_known_secrets', ()))}",
            f"scope.allowed_hosts: {json.dumps(state_dict['scope']['allowed_hosts'], ensure_ascii=False)}",
            f"scope.allowed_protocols: {json.dumps(state_dict['scope']['allowed_protocols'], ensure_ascii=False)}",
            f"scope.allowed_ports: {json.dumps(state_dict['scope']['allowed_ports'], ensure_ascii=False)}",
            f"scope.destructive_actions: {json.dumps(state_dict['scope']['destructive_actions'])}",
            f"goal: {state_dict['goal']}",
            f"available_session_refs: {json.dumps(state.available_session_refs, ensure_ascii=False)}",
            f"findings: {json.dumps(state_dict['findings'], ensure_ascii=False)}",
            f"attempted_actions: {json.dumps(attempted_actions, ensure_ascii=False)}",
            f"skipped_actions: {json.dumps(skipped_actions, ensure_ascii=False)}",
            f"rejected_actions: {json.dumps(rejected_actions, ensure_ascii=False)}",
            f"evidence_refs: {json.dumps(evidence_refs, ensure_ascii=False)}",
            "execution_evidence_links: "
            + json.dumps(state.execution_evidence_links, ensure_ascii=False),
            f"discovered_hints: {json.dumps(discovered_hints, ensure_ascii=False)}",
            "graph_overview: "
            + json.dumps(state_dict.get("graph_overview", {}), ensure_ascii=False),
            "graph_query_results: "
            + json.dumps(state_dict.get("graph_query_results", []), ensure_ascii=False),
            "assistant_text_context (unexecuted model text; not evidence): "
            + json.dumps(
                state_dict.get("assistant_text_records", []),
                ensure_ascii=False,
            ),
        ]
        if compacted is not None:
            lines.insert(
                9,
                "context_summary: "
                + json.dumps(compacted.summary.to_dict(), ensure_ascii=False),
            )
        return "\n".join(lines)

    def _call_model(
        self, prompt: str, *, enforce_roe: bool = True, use_history: bool = True
    ) -> PlannerModelResponse:
        """선택된 Provider를 호출하고 provider-neutral 응답을 반환한다.

        어떤 provider를 쓰든(DeepSeek/Ollama) 동일한 system prompt와 동일한
        user prompt를 사용한다 -- 이번 작업에서는 provider별 prompt tuning을
        하지 않는다. system prompt는 self.allowed_action_types에 따라
        결정된다(Planner Action Space, 이번 작업 지정 용어) -- 기본값
        (http_request만)이면 기존 SYSTEM_PROMPT와 글자 그대로 동일하다.
        """
        system_prompt = _build_system_prompt(
            self.allowed_action_types,
            enforce_roe=enforce_roe,
        )
        system_prompt += (
            "\n\n응답 경로:\n"
            "- 제공된 function tool 중 정확히 하나를 우선 호출하라.\n"
            "- Graph 상세 정보가 필요하면 read-only graph query tool을 호출하라.\n"
            "- Action 제안에 실제 참조한 Fact만 planner_referenced_fact_ids에 넣어라.\n"
            "- 다음 행동이 없으면 finish_planning을 호출하라.\n"
            "- function tool을 사용할 수 없는 경우에만 기존 JSON object 형식으로 반환하라."
        )
        generate_messages = getattr(self._provider, "generate_messages", None)
        if use_history and callable(generate_messages):
            if not self._conversation_messages:
                self._conversation_messages = [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": prompt},
                ]
            return generate_messages(
                messages=list(self._conversation_messages),
                max_tokens=self.max_output_tokens,
                thinking=False,
                tools=self._model_tools(),
            )
        response = self._provider.generate(
            system_prompt=system_prompt,
            user_prompt=prompt,
            max_tokens=self.max_output_tokens,
            thinking=False,
            tools=self._model_tools(),
        )
        return response

    def _model_tools(self) -> list[dict[str, Any]]:
        return _build_planner_tools(self.allowed_action_types)

    def _parse_model_response(
        self, response: PlannerModelResponse
    ) -> ActionProposal | None:
        """Prefer one tool call; fall back to the existing content JSON parser."""
        if not response.tool_calls:
            action = self._parse_response(response.content)
            if (
                action is not None
                and action.action_type not in self.allowed_action_types
            ):
                raise ValueError(
                    "Planner Action Space에 허용되지 않은 action_type입니다: "
                    f"{action.action_type!r}"
                )
            return action
        if len(response.tool_calls) != 1:
            raise ValueError("LLM 응답에는 tool call이 정확히 하나만 있어야 합니다.")
        return self._parse_tool_call(response.tool_calls[0])

    def _parse_tool_call(self, tool_call: PlannerToolCall) -> ActionProposal | None:
        """Convert one provider-neutral tool call into a validated proposal."""
        arguments = tool_call.arguments
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except json.JSONDecodeError as exc:
                raise ValueError("LLM tool arguments가 유효한 JSON이 아닙니다.") from exc
        if not isinstance(arguments, dict):
            raise TypeError("LLM tool arguments는 JSON object여야 합니다.")

        if tool_call.name == "finish_planning":
            unknown = set(arguments) - {"reason"}
            if unknown:
                raise ValueError("finish_planning에 허용되지 않은 argument가 있습니다.")
            return None

        action_type = _TOOL_ACTION_TYPES.get(tool_call.name)
        if action_type is None or action_type not in self.allowed_action_types:
            raise ValueError(f"허용되지 않은 planner tool입니다: {tool_call.name!r}")

        payload = dict(arguments)
        provided_action_type = payload.get("action_type")
        if provided_action_type is not None and provided_action_type != action_type:
            raise ValueError("tool 이름과 action_type이 일치하지 않습니다.")
        payload["action_type"] = action_type
        return ActionProposal.from_dict(payload)

    def _parse_response(self, raw_text: str) -> ActionProposal | None:
        """LLM 응답 텍스트를 ActionProposal 또는 None으로 변환한다."""
        cleaned_text = _strip_markdown_code_block(raw_text)

        if cleaned_text.strip().lower() == "null":
            return None

        try:
            data: Any = json.loads(cleaned_text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"LLM 응답을 JSON으로 파싱하지 못했습니다: {exc}")

        if data is None:
            return None

        if not isinstance(data, dict):
            raise TypeError("LLM 응답은 JSON object 또는 빈 JSON 객체 {}여야 합니다.")

        if not data:
            return None

        return ActionProposal.from_dict(data)
