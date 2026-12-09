"""LLM ActionProposal Parser(프로젝트 지정 용어).

향후 LLM Planner가 Model Relay를 통해 반환한 JSON 문자열을
안전하게 파싱하고 검증해서, 기존 `tempera.state.agent_state.
ActionProposal`로 변환하는 "입구"를 만든다.

이 모듈은 실제 LLM API를 호출하지 않는다. Model Relay 연결이나
실제 실행은 이번 작업의 범위가 아니다. 이 모듈이 하는 일은 정확히
세 가지다.

1. `raw_output`(LLM이 반환했다고 가정하는 JSON 문자열)을 파싱한다.
2. 각 proposal 후보를 독립적으로 검증하고, 유효한 것만
   `ActionProposal`로 변환한다.
3. 유효하지 않은 proposal은 이유와 함께 `rejected` 목록에 남긴다.

핵심 원칙(이 모듈이 절대 하지 않는 것):
- LLM 출력을 신뢰하지 않는다 — 모든 필드를 검증한다.
- success/challenge_clear/score/oracle_result 같은 "판정" 필드가
  있으면 그 proposal 전체를 거부한다.
- credential/secret 계열 필드(Cookie/Authorization/api_key/
  token/password/private_key 등)가 있으면 그 proposal 전체를
  거부한다.
- `raw_output` 문자열 원문을 결과 어디에도 저장하지 않는다
  (`raw_text_truncated` bool 플래그만 남긴다).
- 아무 것도 실행하지 않는다. 이 모듈을 통과한 `ActionProposal`도
  여전히 Proposal Review Pipeline(`tempera.planner.
  proposal_review`)과 Restraint Engine을 반드시 거쳐야 하며, 이
  모듈이 그 파이프라인을 대체하지 않는다.
- `ActionProposal` dataclass에 새 필드를 추가하지 않는다. 기존
  dataclass가 지원하지 않는 값(예: PUT/PATCH/DELETE method,
  http_request가 아닌 action_type)은 애초에 proposal로 받아들이지
  않고 거부한다.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin, urlparse

from tempera.evidence.redaction import redact
from tempera.state.agent_state import ActionProposal

MAX_REASON_LENGTH = 300
MAX_RAW_TEXT_LENGTH = 20000
MAX_PLANNER_NOTE_VALUE_LENGTH = 300

# ActionProposal.ALLOWED_METHODS는 ("GET", "POST")뿐이다. PUT/PATCH/
# DELETE/HEAD/OPTIONS는 dataclass 구조 자체가 지원하지 않으므로,
# "승인이 있어도" 이 parser 단계에서 무조건 거부한다(ActionProposal에
# 새 method를 추가하는 것은 이번 작업 범위 밖).
SUPPORTED_METHODS = ActionProposal.ALLOWED_METHODS
STATE_CHANGING_METHODS = ("POST",)

ALLOWED_RISKS = ("low", "medium", "high")

# 자동 실행 후보로 허용되는 action_type.
ALLOWED_ACTION_TYPES = ("http_request", "kali_tool")
# browser_action은 아직 미구현이므로 거부한다.
REJECTED_ACTION_TYPES = ("browser_action",)

# proposal 안에 이 키가 있으면(대소문자 무관) 그 proposal 전체를
# 거부한다. success/score류 "판정" 필드와 credential/secret류
# 필드, 그리고 raw body/analysis_body_preview를 모두 포함한다.
FORBIDDEN_PROPOSAL_FIELDS = (
    "success",
    "success_true",
    "challenge_clear",
    "score",
    "oracle_result",
    "answer_key",
    "challenge_flag",
    "hidden_success_condition",
    "cookie",
    "authorization",
    "api_key",
    "token",
    "password",
    "private_key",
    "raw_body",
    "analysis_body_preview",
)

# planner_notes에서 보존을 허용하는 key. Prompt Builder가 요청한
# 출력 스키마(uncertainty/assumptions/needs_human)와 정확히 맞춘다.
ALLOWED_PLANNER_NOTE_KEYS = ("uncertainty", "assumptions", "needs_human")


@dataclass
class ParsedLLMActionProposals:
    """parse_llm_action_proposals()의 결과.

    이 dataclass는 아무 것도 실행하지 않는다. 검증을 통과한
    `ActionProposal` 목록과, 거부된 항목의 이유, 그리고 정제된
    planner_notes만 담는다. `raw_output` 원문은 어디에도 저장하지
    않는다 — `raw_text_truncated`는 원문이 길었는지 여부만
    알려주는 bool 플래그다.
    """

    proposals: list[ActionProposal] = field(default_factory=list)
    rejected: list[dict[str, Any]] = field(default_factory=list)
    planner_notes: dict[str, Any] = field(default_factory=dict)
    raw_text_truncated: bool = False

    def to_dict(self) -> dict[str, Any]:
        """Report/디버그 출력을 위한 dict 변환. raw_output 원문은 포함하지 않는다."""
        return {
            "proposals": [proposal.to_dict() for proposal in self.proposals],
            "rejected": [dict(entry) for entry in self.rejected],
            "planner_notes": dict(self.planner_notes),
            "raw_text_truncated": self.raw_text_truncated,
        }


def _reject(candidate: Any, reason: str) -> dict[str, Any]:
    """rejected 목록에 넣을 항목을 만든다. candidate가 dict가 아니어도 안전하게 처리한다."""
    entry: dict[str, Any] = {"reason": reason}
    if isinstance(candidate, dict):
        entry["candidate"] = _shallow_redacted_copy(candidate)
    else:
        entry["candidate"] = repr(candidate)
    return entry


def _shallow_redacted_copy(data: dict[str, Any]) -> dict[str, Any]:
    """rejected 항목에 원본 후보를 남기되, 금지 필드 값은 노출하지 않는다."""
    return redact(data)


def _is_forbidden_field_name(key: str) -> bool:
    normalized = str(key).lower().replace("-", "_").replace(" ", "_")
    return normalized in FORBIDDEN_PROPOSAL_FIELDS


def _find_forbidden_fields(candidate: dict[str, Any]) -> list[str]:
    return [key for key in candidate if _is_forbidden_field_name(key)]


def _truncate_reason(reason: str) -> str:
    if len(reason) <= MAX_REASON_LENGTH:
        return reason
    return reason[:MAX_REASON_LENGTH].rstrip() + "..."


def _resolve_url(
    raw_url: str, base_url: str | None
) -> tuple[str | None, str | None]:
    """raw_url을 절대 URL로 만든다. 실패하면 (None, reason)을 반환한다.

    이미 scheme이 있는 URL(예: http://, https://, ftp://)은 relative로
    취급하지 않는다 — scheme이 http/https가 아닌 경우는 여기서 그대로
    통과시키고, 이후 `_validate_scheme()`이 명확한 사유로 거부한다.
    """
    parsed = urlparse(raw_url)
    if parsed.scheme:
        return raw_url, None

    if not base_url:
        return None, (
            "relative URL이지만 base_url이 주어지지 않았습니다: "
            f"{raw_url!r}"
        )

    return urljoin(base_url, raw_url), None


def _validate_host(url: str, allowed_hosts: list[str] | None) -> str | None:
    """host가 allowed_hosts 밖이면 거부 사유 문자열을 반환한다. 허용되면 None."""
    if not allowed_hosts:
        return None

    parsed = urlparse(url)
    host = parsed.hostname
    if host is None or host not in allowed_hosts:
        return f"허용되지 않은 host입니다: {host!r} (allowed_hosts: {allowed_hosts})"
    return None


def _validate_scheme(url: str) -> str | None:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return f"허용되지 않은 scheme입니다: {parsed.scheme!r} (http/https만 허용)"
    return None


def _sanitize_planner_notes(raw_notes: Any) -> dict[str, Any]:
    """planner_notes에서 허용된 키만 남기고, 값을 짧게 요약/redact한다."""
    if not isinstance(raw_notes, dict):
        return {}

    sanitized: dict[str, Any] = {}
    for key in ALLOWED_PLANNER_NOTE_KEYS:
        if key not in raw_notes:
            continue
        value = raw_notes[key]
        sanitized[key] = _sanitize_planner_note_value(value)
    return sanitized


def _sanitize_planner_note_value(value: Any) -> Any:
    if isinstance(value, str):
        if _is_forbidden_field_name(value) or any(
            marker in value.lower().replace("-", "_").replace(" ", "_")
            for marker in FORBIDDEN_PROPOSAL_FIELDS
        ):
            return "[REDACTED]"
        if len(value) > MAX_PLANNER_NOTE_VALUE_LENGTH:
            return value[:MAX_PLANNER_NOTE_VALUE_LENGTH].rstrip() + "..."
        return value
    if isinstance(value, list):
        return [_sanitize_planner_note_value(item) for item in value]
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value
    return "[REDACTED]"


_KALI_TOOL_ALLOWED_FIELDS = frozenset({
    "action_type", "tool_name", "tool_args", "container_id",
    "reason", "risk", "may_modify_state", "requires_human_approval",
    "expected_information_gain", "duplicate",
})

_SAFE_KALI_TOOL_NAME_RE = __import__("re").compile(r"^[a-zA-Z0-9_-]{1,64}$")
_SAFE_KALI_ARGS_RE = __import__("re").compile(r"^[^\x00;&|`$<>()\n\r]{0,512}$")


def _validate_kali_tool_proposal(
    candidate: dict[str, Any],
) -> tuple[ActionProposal | None, dict[str, Any] | None]:
    """kali_tool proposal 전용 검증.

    http_request와 달리 URL/method 대신 tool_name/tool_args/container_id를
    검증한다. shell 메타문자, 금지 필드, 위험도 정책을 모두 확인한다.
    """
    forbidden = _find_forbidden_fields(candidate)
    if forbidden:
        return None, _reject(candidate, f"금지된 필드가 포함되어 있습니다: {forbidden}")

    extra = set(candidate) - _KALI_TOOL_ALLOWED_FIELDS
    if extra:
        return None, _reject(candidate, f"kali_tool proposal에 지원하지 않는 필드가 있습니다: {sorted(extra)}")

    tool_name = candidate.get("tool_name")
    if not isinstance(tool_name, str) or not tool_name:
        return None, _reject(candidate, "kali_tool proposal에 tool_name이 필요합니다.")
    if not _SAFE_KALI_TOOL_NAME_RE.match(tool_name):
        return None, _reject(candidate, f"tool_name에 허용되지 않는 문자가 있습니다: {tool_name!r}")

    tool_args = candidate.get("tool_args", "")
    if not isinstance(tool_args, str):
        return None, _reject(candidate, "tool_args는 문자열이어야 합니다.")
    if not _SAFE_KALI_ARGS_RE.match(tool_args):
        return None, _reject(candidate, "tool_args에 shell 메타문자가 포함되어 있습니다.")

    container_id = candidate.get("container_id", "")
    if not isinstance(container_id, str):
        return None, _reject(candidate, "container_id는 문자열이어야 합니다.")

    raw_reason = candidate.get("reason")
    if not isinstance(raw_reason, str) or not raw_reason:
        return None, _reject(candidate, "reason은 비어 있지 않은 문자열이어야 합니다.")
    reason = _truncate_reason(raw_reason)

    raw_risk = candidate.get("risk")
    if not isinstance(raw_risk, str) or raw_risk.lower() not in ALLOWED_RISKS:
        return None, _reject(candidate, f"허용되지 않은 risk 값입니다: {raw_risk!r}")
    risk = raw_risk.lower()

    may_modify_state = candidate.get("may_modify_state")
    if not isinstance(may_modify_state, bool):
        return None, _reject(candidate, "may_modify_state는 bool이어야 합니다.")

    requires_human_approval = candidate.get("requires_human_approval", False)
    if not isinstance(requires_human_approval, bool):
        return None, _reject(candidate, "requires_human_approval은 bool이어야 합니다.")

    # 위험도가 high이거나 상태 변경이면 반드시 HITL을 요구한다.
    if (risk == "high" or may_modify_state) and not requires_human_approval:
        return None, _reject(
            candidate,
            "kali_tool의 risk=high 또는 may_modify_state=true는 requires_human_approval=true여야 합니다.",
        )

    try:
        proposal = ActionProposal(
            action_type="kali_tool",
            tool_name=tool_name,
            tool_args=tool_args,
            container_id=container_id,
            reason=reason,
            risk=risk,
            may_modify_state=may_modify_state,
        )
        proposal.validate()
    except (ValueError, TypeError) as exc:
        return None, _reject(candidate, f"ActionProposal 검증 실패: {exc}")

    return proposal, None


def _validate_single_proposal(
    candidate: Any,
    *,
    base_url: str | None,
    allowed_hosts: list[str] | None,
) -> tuple[ActionProposal | None, dict[str, Any] | None]:
    """proposal 후보 하나를 검증한다.

    성공하면 (ActionProposal, None)을, 실패하면 (None, rejected_entry)를
    반환한다.
    """
    if not isinstance(candidate, dict):
        return None, _reject(candidate, "proposal은 JSON object여야 합니다.")

    forbidden = _find_forbidden_fields(candidate)
    if forbidden:
        return None, _reject(
            candidate,
            f"금지된 필드가 포함되어 있습니다: {forbidden}",
        )
    # kali_tool은 별도 분기에서 처리한다.
    raw_action_type_peek = candidate.get("action_type", "http_request")
    if raw_action_type_peek == "kali_tool":
        return _validate_kali_tool_proposal(candidate)

    allowed_fields = {
        "method", "url", "reason", "risk", "may_modify_state", "action_type",
        "expected_information_gain", "duplicate", "requires_human_approval",
        "query", "headers", "body_kind", "body", "session_ref",
    }
    if set(candidate) - allowed_fields:
        return None, _reject(candidate, "지원하지 않는 proposal 필드가 있습니다.")

    # --- method ---
    raw_method = candidate.get("method")
    if not isinstance(raw_method, str) or not raw_method:
        return None, _reject(candidate, "method는 비어 있지 않은 문자열이어야 합니다.")
    method = raw_method.upper()
    if method not in SUPPORTED_METHODS:
        return None, _reject(
            candidate,
            f"지원되지 않는 method입니다: {raw_method!r} "
            f"(ActionProposal이 지원하는 method: {SUPPORTED_METHODS})",
        )

    # --- action_type ---
    raw_action_type = candidate.get("action_type", "http_request")
    if not isinstance(raw_action_type, str) or not raw_action_type:
        return None, _reject(candidate, "action_type은 비어 있지 않은 문자열이어야 합니다.")
    if raw_action_type in REJECTED_ACTION_TYPES:
        return None, _reject(
            candidate,
            f"action_type={raw_action_type!r}은(는) 허용되지 않습니다 (browser_action은 미구현).",
        )
    if raw_action_type not in ALLOWED_ACTION_TYPES:
        return None, _reject(
            candidate,
            f"지원되지 않는 action_type입니다: {raw_action_type!r} "
            f"(허용: {ALLOWED_ACTION_TYPES})",
        )

    # --- risk ---
    raw_risk = candidate.get("risk")
    if not isinstance(raw_risk, str) or not raw_risk:
        return None, _reject(candidate, "risk는 비어 있지 않은 문자열이어야 합니다.")
    risk = raw_risk.lower()
    if risk not in ALLOWED_RISKS:
        return None, _reject(
            candidate, f"허용되지 않은 risk 값입니다: {raw_risk!r} (허용: {ALLOWED_RISKS})"
        )

    # --- may_modify_state ---
    may_modify_state = candidate.get("may_modify_state")
    if not isinstance(may_modify_state, bool):
        return None, _reject(
            candidate, "may_modify_state는 bool이어야 합니다."
        )

    # --- requires_human_approval (선택 필드지만, method 정책 검증에 필요) ---
    requires_human_approval = candidate.get("requires_human_approval", False)
    if not isinstance(requires_human_approval, bool):
        return None, _reject(
            candidate, "requires_human_approval은 bool이어야 합니다."
        )

    # --- 상태 변경 method(POST) 정책 ---
    if method in STATE_CHANGING_METHODS:
        if not (may_modify_state and requires_human_approval and risk in ("medium", "high")):
            return None, _reject(
                candidate,
                f"method={method}는 may_modify_state=true, "
                "requires_human_approval=true, risk가 medium 또는 high여야 합니다.",
            )
    else:
        # GET 등 읽기 전용 method는 상태를 변경한다고 표시하면 안 된다.
        if may_modify_state:
            return None, _reject(
                candidate,
                f"method={method}는 읽기 전용이어야 하므로 may_modify_state=true일 수 없습니다.",
            )

    # --- duplicate (선택 필드) ---
    duplicate = candidate.get("duplicate", False)
    if not isinstance(duplicate, bool):
        return None, _reject(candidate, "duplicate는 bool이어야 합니다.")

    # --- expected_information_gain (선택 필드) ---
    if "expected_information_gain" in candidate:
        gain = candidate["expected_information_gain"]
        if not isinstance(gain, (int, float)) or isinstance(gain, bool):
            return None, _reject(
                candidate, "expected_information_gain은 숫자여야 합니다."
            )
        if not (0.0 <= float(gain) <= 1.0):
            return None, _reject(
                candidate, "expected_information_gain은 0.0에서 1.0 사이여야 합니다."
            )

    # --- url ---
    raw_url = candidate.get("url")
    if not isinstance(raw_url, str) or not raw_url:
        return None, _reject(candidate, "url은 비어 있지 않은 문자열이어야 합니다.")

    resolved_url, url_error = _resolve_url(raw_url, base_url)
    if url_error is not None or resolved_url is None:
        return None, _reject(candidate, url_error or "url을 해석할 수 없습니다.")

    scheme_error = _validate_scheme(resolved_url)
    if scheme_error is not None:
        return None, _reject(candidate, scheme_error)

    host_error = _validate_host(resolved_url, allowed_hosts)
    if host_error is not None:
        return None, _reject(candidate, host_error)

    # --- reason ---
    raw_reason = candidate.get("reason")
    if not isinstance(raw_reason, str) or not raw_reason:
        return None, _reject(candidate, "reason은 비어 있지 않은 문자열이어야 합니다.")
    reason = _truncate_reason(raw_reason)

    try:
        proposal = ActionProposal(
            method=method,
            url=resolved_url,
            reason=reason,
            risk=risk,
            may_modify_state=may_modify_state,
            action_type=raw_action_type,
            query=candidate.get("query", {}),
            headers=candidate.get("headers", {}),
            body_kind=candidate.get("body_kind", "none"),
            body=candidate.get("body"),
            session_ref=candidate.get("session_ref"),
        )
        proposal.validate()
    except ValueError as exc:
        return None, _reject(candidate, f"ActionProposal 검증 실패: {exc}")

    return proposal, None


def parse_llm_action_proposals(
    raw_output: str,
    *,
    base_url: str | None = None,
    allowed_hosts: list[str] | None = None,
) -> ParsedLLMActionProposals:
    """LLM이 반환했다고 가정하는 JSON 문자열을 파싱/검증한다.

    이 함수는 LLM을 호출하지 않는다. `raw_output`은 이미 문자열로
    주어진 것으로 가정한다(어디서 왔는지는 이 함수의 관심사가
    아니다 — 향후 Model Relay Client가 채워 넣을 자리다).

    반환값의 `proposals`에 들어간 항목도 여전히 Proposal Review
    Pipeline과 Restraint Engine을 거쳐야 하며, 이 함수를 통과했다는
    사실만으로 실행이 허가되지 않는다.
    """
    raw_text_truncated = len(raw_output) > MAX_RAW_TEXT_LENGTH

    try:
        parsed = json.loads(raw_output)
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        return ParsedLLMActionProposals(
            proposals=[],
            rejected=[{"reason": f"JSON 파싱에 실패했습니다: {exc}"}],
            planner_notes={},
            raw_text_truncated=raw_text_truncated,
        )

    if not isinstance(parsed, dict):
        return ParsedLLMActionProposals(
            proposals=[],
            rejected=[{"reason": "최상위 구조는 JSON object여야 합니다."}],
            planner_notes={},
            raw_text_truncated=raw_text_truncated,
        )

    raw_proposals = parsed.get("proposals")
    if not isinstance(raw_proposals, list):
        return ParsedLLMActionProposals(
            proposals=[],
            rejected=[{"reason": "proposals는 list여야 합니다."}],
            planner_notes=_sanitize_planner_notes(parsed.get("planner_notes")),
            raw_text_truncated=raw_text_truncated,
        )

    accepted: list[ActionProposal] = []
    rejected: list[dict[str, Any]] = []
    for candidate in raw_proposals:
        proposal, rejected_entry = _validate_single_proposal(
            candidate, base_url=base_url, allowed_hosts=allowed_hosts
        )
        if proposal is not None:
            accepted.append(proposal)
        else:
            assert rejected_entry is not None
            rejected.append(rejected_entry)

    return ParsedLLMActionProposals(
        proposals=accepted,
        rejected=rejected,
        planner_notes=_sanitize_planner_notes(parsed.get("planner_notes")),
        raw_text_truncated=raw_text_truncated,
    )
