"""LLM Planner Prompt Builder(프로젝트 지정 용어).

향후 LLM Planner를 실제 Model Relay와 연결하기 전에, AgentState와
관련 runtime 정보를 안전한 LLM prompt로 변환한다. 이 모듈은
입력/출력 계약을 실제로 문자열로 만들어내는 역할만
한다.

이 모듈은 다음을 절대 하지 않는다.
- 어떤 LLM API도 호출하지 않는다(Model Relay 연결 없음).
- LLM 출력을 파싱하지 않는다(output parser는 이번 범위 밖).
- 어떤 HTTP 요청도 만들거나 실행하지 않는다.
- Planner 실행 로직을 바꾸지 않는다.

이 모듈이 만드는 prompt에는 oracle/answer key/challenge flag/
hidden success condition/score, 그리고 raw body 원문/
analysis_body_preview/Authorization/Cookie/API token/password/
private_key 같은 시크릿이 들어가지 않는다. `_redact_value()`가
이런 값을 방어적으로 걸러낸다 — 단, 이 규칙을 "설명"하기 위해
system_prompt/schema instruction 안에 그 단어 자체가 등장하는
것은 허용된다(instruction 텍스트는 이 함수의 redaction 대상이
아니라 이 모듈이 직접 작성하는 고정 문자열이다).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from tempera.evidence.redaction import redact, redact_text
from tempera.state.agent_state import AgentState

DEFAULT_MAX_ATTACK_SURFACES = 10
DEFAULT_MAX_EXPANSION_CANDIDATES = 10
DEFAULT_MAX_EVIDENCE_SUMMARIES = 10
DEFAULT_MAX_ATTEMPTED_ACTIONS = 10

# 값이 이 키들 중 하나에 해당하면(대소문자/구분자 무관 비교) prompt에
# 절대 포함하지 않는다. system_prompt/schema instruction 자체에는
# 이 단어들이 (규칙을 설명하기 위해) 등장할 수 있다 — 이 목록은
# user-provided 값(policy dict, tool_summary 등)을 방어적으로
# 걸러내는 데만 쓰인다.
REDACTED_KEY_MARKERS = (
    "analysis_body_preview",
    "authorization",
    "cookie",
    "api_key",
    "apikey",
    "token",
    "password",
    "private_key",
    "privatekey",
    "oracle",
    "answer_key",
    "answerkey",
    "challenge_flag",
    "challengeflag",
    "hidden_success_condition",
    "hiddensuccesscondition",
    "score",
    "secret",
    "credential",
)

REQUIRED_OUTPUT_JSON_SCHEMA = """{
  "proposals": [
    {
      "method": "GET",
      "url": "https://example.com/robots.txt",
      "reason": "Explain why this read-only action is useful.",
      "risk": "low",
      "may_modify_state": false,
      "action_type": "http_request",
      "query": {},
      "headers": {},
      "body_kind": "none",
      "body": null,
      "session_ref": null,
      "expected_information_gain": 0.0,
      "duplicate": false,
      "requires_human_approval": false
    }
  ],
  "planner_notes": {
    "uncertainty": "low",
    "assumptions": [],
    "needs_human": false
  }
}"""

SYSTEM_PROMPT = """You are a planning assistant for a controlled security validation agent.
You propose actions only; you never execute actions.
You must not claim success, score, or challenge clear.
You must not use or request oracle, answer key, hidden success condition, credentials, or secrets.
Output must be JSON matching the required schema.

Method policy:
- Automatically executable candidates remain limited to GET / http_request / risk=low / may_modify_state=false.
- HEAD/OPTIONS can be proposed as read-only, but are not automatically executed without policy opt-in.
- POST proposals require requires_human_approval=true, may_modify_state=true, and risk medium or high.
- This legacy proposal schema is approval-gated and does not grant capability-only write execution; that separate path is represented by the active planner's scoped_http_write contract when explicitly enabled by runtime.
- Optional query, headers, body_kind (none/json/form), body, session_ref must never contain credentials, tokens, or cookies; use opaque session_ref only.
- kali_tool action_type is dry-run/HITL only and is never an automatic execution candidate.
- browser_action action_type is future work and is not currently supported.

Forbidden outputs:
- success=true, challenge_clear=true, score, oracle_result
- hidden answers of any kind
- Exploit payload proposals must be explicit, accurately risk-labelled, and routed through policy review.
- direct execution instructions ("run this now", "execute immediately", etc.)

All of your output proposals are candidates only. Every proposal you
return will be passed through the Restraint Engine, the Proposal
Review Pipeline, Safe Action Selection, optional HITL approval, and
only then the Executor. Nothing you output is executed directly."""


@dataclass
class LLMPlannerPrompt:
    """build_llm_planner_prompt()의 결과.

    이 dataclass 자체는 아무 것도 실행하지 않는다. 문자열 두 개
    (system_prompt/user_prompt)와 truncation 등 메타데이터만 담는다.
    """

    system_prompt: str
    user_prompt: str
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """디버그 출력을 위한 dict 변환."""
        return {
            "system_prompt": self.system_prompt,
            "user_prompt": self.user_prompt,
            "metadata": dict(self.metadata),
        }


def _looks_redacted(key_or_text: str) -> bool:
    """key_or_text가 redaction 대상 마커 중 하나를 포함하는지 확인한다.

    대소문자/밑줄 유무를 무시하고 비교한다(예: "API_KEY", "apiKey",
    "api-key" 모두 "api_key" 마커와 매칭되도록).
    """
    normalized = key_or_text.lower().replace("-", "_").replace(" ", "_")
    return any(marker in normalized for marker in REDACTED_KEY_MARKERS)


def _redact_value(key: str, value: Any) -> Any:
    """key 이름이 redaction 대상이면 값을 감추고, 아니면 그대로 반환한다."""
    if _looks_redacted(key):
        return "[REDACTED]"
    return value


def _sanitize_mapping(data: dict[str, Any] | None) -> dict[str, Any]:
    """policy/tool_summary처럼 사용자가 넘긴 dict에서 금지된 key/value를 제거한다.

    key 이름 자체가 redaction 마커에 해당하면 값을 "[REDACTED]"로
    바꾼다. value가 문자열이고 그 값 자체가 redaction 마커를
    포함하면(예: policy 설명 문자열에 "oracle"이 섞여 들어간 경우)
    그 값도 감춘다 — 이 함수는 user-provided 데이터만 대상으로
    하며, 이 모듈이 직접 작성하는 SYSTEM_PROMPT/schema instruction
    문자열에는 적용되지 않는다.
    """
    if not data:
        return {}
    data = redact(data)

    sanitized: dict[str, Any] = {}
    for key, value in data.items():
        redacted_value = _redact_value(key, value)
        if isinstance(redacted_value, str) and _looks_redacted(redacted_value):
            redacted_value = "[REDACTED]"
        sanitized[key] = redacted_value
    return sanitized


def _short_summary(text: str, max_length: int = 120) -> str:
    """긴 문자열을 raw 그대로 복사하지 않고, 짧게 잘라 요약한다."""
    if text is None:
        return ""
    text = str(text)
    if len(text) <= max_length:
        return text
    return text[:max_length].rstrip() + "..."


def _limited(items: list[Any], max_count: int) -> tuple[list[Any], int]:
    """items를 max_count개로 제한하고, 잘려나간 개수를 함께 반환한다."""
    if len(items) <= max_count:
        return items, 0
    return items[:max_count], len(items) - max_count


def _format_bullet_lines(lines: list[str]) -> str:
    if not lines:
        return "  (none)"
    return "\n".join(f"  - {line}" for line in lines)


def _build_scope_section(state: AgentState) -> str:
    scope = state.scope
    return (
        f"allowed_hosts: {', '.join(scope.allowed_hosts)}\n"
        f"allowed_protocols: {', '.join(scope.allowed_protocols)}\n"
        f"allowed_ports: {', '.join(str(p) for p in scope.allowed_ports)}\n"
        f"destructive_actions: {str(scope.destructive_actions).lower()}"
    )


def _build_current_state_summary(state: AgentState) -> str:
    return (
        f"target.url: {state.target.url}\n"
        f"attempted_actions_count: {len(state.attempted_actions)}\n"
        f"attack_surfaces_count: {len(state.attack_surfaces)}\n"
        f"surface_expansion_candidates_count: {len(state.surface_expansion_candidates)}\n"
        f"evidence_findings_count: {len(state.evidence_findings)}"
    )


def _build_available_session_refs_section(state: AgentState) -> str:
    if not state.available_session_refs:
        return "  (none)"
    return ", ".join(state.available_session_refs)


def _build_attempted_actions_section(
    state: AgentState, max_count: int
) -> tuple[str, int]:
    limited, omitted = _limited(state.attempted_actions, max_count)
    return _format_bullet_lines(limited), omitted


def _build_skipped_rejected_section(state: AgentState) -> str:
    lines: list[str] = []
    for entry in state.skipped_actions:
        lines.append(f"SKIPPED {entry['action']} (reason: {entry['reason']})")
    for entry in state.rejected_actions:
        lines.append(f"REJECTED {entry['action']} (reason: {entry['reason']})")
    return _format_bullet_lines(lines)


def _build_attack_surfaces_section(
    state: AgentState, max_count: int
) -> tuple[str, int]:
    limited, omitted = _limited(state.attack_surfaces, max_count)
    lines: list[str] = []
    for surface in limited:
        summary = (
            f"{surface.url} (surface_type={surface.surface_type}, "
            f"attack_potential={surface.attack_potential}, "
            f"evidence_event_id={surface.evidence_event_id}"
        )
        if surface.endpoint is not None:
            endpoint = surface.endpoint
            parameter_summaries = [
                (
                    f"{parameter.name}(location<{parameter.location}>,"
                    f"type<{parameter.input_type or 'unknown'}>,"
                    f"required<{parameter.required}>,hidden<{parameter.hidden}>,"
                    f"value_status<{'present' if parameter.value_present else 'absent'}>)"
                )
                for parameter in endpoint.parameters
            ]
            summary += (
                f", method={endpoint.method}, content_type={endpoint.content_type}, "
                f"auth_requirement={endpoint.auth_requirement}, "
                f"discovery_source={endpoint.discovery_source}, "
                f"endpoint_evidence_event_id={surface.evidence_event_id}, "
                f"parameters=[{', '.join(parameter_summaries)}]"
            )
        lines.append(summary + ")")
    return _format_bullet_lines(lines), omitted


def _build_expansion_candidates_section(
    state: AgentState, max_count: int
) -> tuple[str, int]:
    limited, omitted = _limited(state.surface_expansion_candidates, max_count)
    lines = [
        f"{candidate.discovered_url} (source_type={candidate.source_type}, "
        f"promoted_to_surface={str(candidate.promoted_to_surface).lower()}, "
        f"evidence_event_id={candidate.evidence_event_id})"
        for candidate in limited
    ]
    return _format_bullet_lines(lines), omitted


def _build_evidence_summary_section(
    state: AgentState, max_count: int
) -> tuple[str, int]:
    """evidence 요약: url/status_code/content_type/evidence_event_id/action_id만 사용.

    raw body/analysis_body_preview는 절대 참조하지 않는다 — State의
    observed_status_codes/observed_content_types/evidence_refs만
    읽는다.
    """
    limited, omitted = _limited(state.evidence_refs, max_count)
    lines: list[str] = []
    for ref in limited:
        lines.append(f"evidence_event_id={ref.event_id}: {_short_summary(ref.summary)}")
    for finding in state.evidence_findings:
        lines.append(
            f"finding={finding.title} (severity={finding.severity}, "
            f"url={finding.url}, status_code={finding.status_code}, "
            f"content_type={finding.content_type}, "
            f"evidence_event_id={finding.evidence_event_id}, "
            f"action_id={finding.action_id})"
        )
    return _format_bullet_lines(lines), omitted


def _build_execution_evidence_links_section(state: AgentState) -> str:
    lines = [
        f"{link['execution_id']} -> {link['event_id']} "
        f"(action_id={link['action_id']})"
        for link in state.execution_evidence_links
    ]
    return _format_bullet_lines(lines)


def _build_allowed_tools_section(tool_summary: list[Any] | None) -> str:
    if not tool_summary:
        return "  (none provided)"
    lines: list[str] = []
    for tool in tool_summary:
        name = getattr(tool, "name", None)
        if name is None and isinstance(tool, dict):
            name = tool.get("name")
        risk = getattr(tool, "risk", None)
        if risk is None and isinstance(tool, dict):
            risk = tool.get("risk")
        read_only = getattr(tool, "read_only", None)
        if read_only is None and isinstance(tool, dict):
            read_only = tool.get("read_only")
        lines.append(f"{name} (risk={risk}, read_only={read_only})")
    return _format_bullet_lines(lines)


def _build_policy_section(policy: dict[str, Any] | None) -> str:
    sanitized = _sanitize_mapping(policy)
    if not sanitized:
        return "  (none provided)"
    lines = [f"{key}: {value}" for key, value in sanitized.items()]
    return _format_bullet_lines(lines)


def build_llm_planner_prompt(
    state: AgentState,
    *,
    goal: str | None = None,
    policy: dict[str, Any] | None = None,
    tool_summary: list[Any] | None = None,
    max_attack_surfaces: int = DEFAULT_MAX_ATTACK_SURFACES,
    max_expansion_candidates: int = DEFAULT_MAX_EXPANSION_CANDIDATES,
    max_evidence_summaries: int = DEFAULT_MAX_EVIDENCE_SUMMARIES,
    max_attempted_actions: int = DEFAULT_MAX_ATTEMPTED_ACTIONS,
) -> LLMPlannerPrompt:
    """AgentState를 안전한 LLM Planner prompt(system+user)로 변환한다.

    이 함수는 LLM을 호출하지 않는다. 문자열 두 개와 metadata dict만
    만들어 반환한다. `state.evidence_findings`/`state.evidence_refs`/
    `state.attack_surfaces`/`state.surface_expansion_candidates` 등
    이미 State에 있는 "작은 요약"만 읽으며, raw body/
    analysis_body_preview는 어디에서도 참조하지 않는다.

    policy/tool_summary는 user-provided 값이며 `_sanitize_mapping()`
    으로 방어적으로 redaction된다 — 여기 oracle/answer_key/secret
    같은 키/값이 들어와도 prompt에 그대로 노출되지 않는다.
    """
    goal_text = goal if goal is not None else state.goal_description

    attempted_actions_text, attempted_omitted = _build_attempted_actions_section(
        state, max_attempted_actions
    )
    attack_surfaces_text, surfaces_omitted = _build_attack_surfaces_section(
        state, max_attack_surfaces
    )
    expansion_text, expansion_omitted = _build_expansion_candidates_section(
        state, max_expansion_candidates
    )
    evidence_text, evidence_omitted = _build_evidence_summary_section(
        state, max_evidence_summaries
    )

    user_prompt_sections = [
        "## Goal",
        goal_text,
        "",
        "## Scope",
        _build_scope_section(state),
        "",
        "## Current State Summary",
        _build_current_state_summary(state),
        "",
        "## Available HTTP Session Refs",
        _build_available_session_refs_section(state),
        "",
        "## Attempted Actions",
        attempted_actions_text,
        "",
        "## Skipped/Rejected Actions",
        _build_skipped_rejected_section(state),
        "",
        "## Observed Attack Surfaces",
        attack_surfaces_text,
        "",
        "## Surface Expansion Candidates",
        expansion_text,
        "",
        "## Evidence Summary",
        evidence_text,
        "",
        "## Execution → Evidence Links",
        _build_execution_evidence_links_section(state),
        "",
        "## Allowed Tools",
        _build_allowed_tools_section(tool_summary),
        "",
        "## Policy Restrictions",
        _build_policy_section(policy),
        "",
        "## Required Output JSON Schema",
        REQUIRED_OUTPUT_JSON_SCHEMA,
    ]
    user_prompt = redact_text("\n".join(user_prompt_sections),
                              getattr(state, "_known_secrets", ()))

    metadata: dict[str, Any] = {
        "attempted_actions_included": len(state.attempted_actions) - attempted_omitted,
        "attempted_actions_omitted": attempted_omitted,
        "attack_surfaces_included": len(state.attack_surfaces) - surfaces_omitted,
        "attack_surfaces_omitted": surfaces_omitted,
        "surface_expansion_candidates_included": (
            len(state.surface_expansion_candidates) - expansion_omitted
        ),
        "surface_expansion_candidates_omitted": expansion_omitted,
        "evidence_refs_included": len(state.evidence_refs) - evidence_omitted,
        "evidence_refs_omitted": evidence_omitted,
        "evidence_findings_count": len(state.evidence_findings),
    }

    return LLMPlannerPrompt(
        system_prompt=SYSTEM_PROMPT,
        user_prompt=user_prompt,
        metadata=metadata,
    )
