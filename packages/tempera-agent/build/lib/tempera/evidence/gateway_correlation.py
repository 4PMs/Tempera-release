"""Gateway Evidence Correlation(프로젝트 지정 용어).

Agent가 실행한 action(Executor가 저장한 evidence)과, Gateway가 별도로
관측한 실제 traffic(`events.jsonl`)을 `action_id`(HTTP 요청 시
`X-Tempera-Action-Id` header로 전달됨) 기준으로 자동 매칭한다.

이 모듈이 다루는 두 종류의 evidence는 서로 다른 것이다.
- Agent evidence(`EvidenceStore`가 저장한 `event_XXXX.json`): Executor가
  "무엇을 요청했고 무엇을 받았는지" 직접 기록한 것.
- Gateway evidence(`events.jsonl`): Agent와 Target 사이의 중간 관측
  지점(Gateway)이 실제로 지나간 traffic을 별도로 관측한 것.

이 모듈은 다음을 절대 하지 않는다.
- 어떤 HTTP 요청도 새로 만들지 않는다. 이미 존재하는 두 evidence
  집합을 읽어 대조만 한다.
- correlation 결과만으로 finding을 만들지 않는다. correlation은
  Evidence-based Finding Validator(프로젝트 지정 용어)의 finding 조건을
  대체하지 않는 보조 신호(LLM self-report 검증용 보조 evidence)일 뿐이다.
- Gateway events 파일이 없거나 읽을 수 없다고 해서 예외를 던져
  Runtime을 죽이지 않는다 — `unavailable`/`error` 상태로 결과를
  남기고 정상적으로 계속 진행된다.
- correlation 실패(unmatched/mismatch)를 "공격 실패"로 해석하지
  않는다. 이는 Gateway 쪽 관측 결과와 Agent 쪽 선언 결과가 다르다는
  사실을 기록할 뿐이다.
"""
from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, unquote

from tempera.evidence.envelope import validate_envelope_consistency

STATUS_DISABLED = "disabled"
STATUS_UNAVAILABLE = "unavailable"
STATUS_COMPLETED = "completed"
STATUS_ERROR = "error"

ALLOWED_SUMMARY_STATUSES = frozenset(
    {STATUS_DISABLED, STATUS_UNAVAILABLE, STATUS_COMPLETED, STATUS_ERROR}
)

MATCH_STATUS_MATCHED = "matched"
MATCH_STATUS_UNMATCHED_DECLARED = "unmatched_declared"
MATCH_STATUS_UNEXPECTED_OBSERVED = "unexpected_observed"
MATCH_STATUS_METHOD_MISMATCH = "method_mismatch"
MATCH_STATUS_URL_MISMATCH = "url_mismatch"
MATCH_STATUS_MISSING_ACTION_ID = "missing_action_id"

ALLOWED_MATCH_STATUSES = frozenset(
    {
        MATCH_STATUS_MATCHED,
        MATCH_STATUS_UNMATCHED_DECLARED,
        MATCH_STATUS_UNEXPECTED_OBSERVED,
        MATCH_STATUS_METHOD_MISMATCH,
        MATCH_STATUS_URL_MISMATCH,
        MATCH_STATUS_MISSING_ACTION_ID,
    }
)

# 한 correlation summary에 담을 match/이벤트 개수 상한. Gateway가 매우
# 많은 이벤트를 남겨도 report/final_state.json이 과도하게 커지지 않게 한다.
MAX_ITEMS_IN_SUMMARY = 200

_ACTION_ID_HEADER_CANDIDATES = ("x-tempera-action-id", "X-Tempera-Action-Id")


@dataclass
class GatewayEvent:
    """Gateway events.jsonl 한 줄을 구조화한 기록.

    Gateway 쪽 구현마다 필드 이름이 조금씩 다를 수 있으므로, 이 모듈은
    자주 쓰이는 위치(top-level, `attributes`, `headers`, `request`,
    `response`)를 관대하게 탐색해 값을 채운다. 원본 줄은 `raw`에 그대로
    보존한다(원본 재현/디버깅용이며, report에는 노출하지 않는다).
    """

    gateway_event_id: str
    action_id: str | None
    method: str | None
    url: str | None
    status_code: int | None
    request_headers: dict[str, Any] = field(default_factory=dict)
    response_headers: dict[str, Any] = field(default_factory=dict)
    timestamp: str | None = None
    source_line_number: int = 0
    raw: dict[str, Any] = field(default_factory=dict)
    matched: bool = False
    run_id: str | None = None
    request_id: str | None = None
    source: str | None = None
    independent: bool | None = None
    observed_by: str | None = None
    correlation_method: str | None = None
    observation_status: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """report/final_state 저장을 위한 dict 변환(raw는 제외).

        `raw`(Gateway가 남긴 원본 줄 전체)는 크기가 클 수 있고 민감한
        헤더 값을 담고 있을 수 있어, 요약 목적의 dict에는 포함하지
        않는다.
        """
        return {
            "gateway_event_id": self.gateway_event_id,
            "action_id": self.action_id,
            "method": self.method,
            "url": self.url,
            "status_code": self.status_code,
            "timestamp": self.timestamp,
            "source_line_number": self.source_line_number,
            "matched": self.matched,
            "run_id": self.run_id,
            "request_id": self.request_id,
            "source": self.source,
            "independent": self.independent,
            "observed_by": self.observed_by,
            "correlation_method": self.correlation_method,
            "observation_status": self.observation_status,
        }


@dataclass
class GatewayCorrelationMatch:
    """Agent가 선언한 action과 Gateway가 관측한 event 사이의 대조 결과 1건.

    `match_status`에 따라 일부 필드는 채워지지 않을 수 있다(예:
    `unmatched_declared`이면 observed_* 필드가 모두 None).
    """

    action_id: str | None
    declared_method: str | None
    declared_url: str | None
    observed_method: str | None
    observed_url: str | None
    observed_status_code: int | None
    gateway_event_id: str | None
    match_status: str
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "action_id": self.action_id,
            "declared_method": self.declared_method,
            "declared_url": self.declared_url,
            "observed_method": self.observed_method,
            "observed_url": self.observed_url,
            "observed_status_code": self.observed_status_code,
            "gateway_event_id": self.gateway_event_id,
            "match_status": self.match_status,
            "notes": list(self.notes),
        }


@dataclass
class GatewayCorrelationSummary:
    """Gateway Evidence Correlation(프로젝트 지정 용어) 실행 1회의 요약.

    이 summary는 finding을 만들지 않는다 — Agent 쪽 선언(declared)과
    Gateway 쪽 관측(observed)이 얼마나 일치/불일치하는지 구조화된
    형태로 기록할 뿐이다.
    """

    enabled: bool = False
    status: str = STATUS_DISABLED
    gateway_events_file: str | None = None
    declared_action_count: int = 0
    observed_event_count: int = 0
    matched_count: int = 0
    unmatched_declared_count: int = 0
    unexpected_observed_count: int = 0
    mismatch_count: int = 0
    missing_action_id_count: int = 0
    matches: list[GatewayCorrelationMatch] = field(default_factory=list)
    unmatched_declared_actions: list[dict[str, Any]] = field(default_factory=list)
    unexpected_observed_events: list[GatewayEvent] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """final_state.json/report 저장을 위한 dict 변환."""
        return {
            "enabled": self.enabled,
            "status": self.status,
            "gateway_events_file": self.gateway_events_file,
            "declared_action_count": self.declared_action_count,
            "observed_event_count": self.observed_event_count,
            "matched_count": self.matched_count,
            "unmatched_declared_count": self.unmatched_declared_count,
            "unexpected_observed_count": self.unexpected_observed_count,
            "mismatch_count": self.mismatch_count,
            "missing_action_id_count": self.missing_action_id_count,
            "matches": [m.to_dict() for m in self.matches[:MAX_ITEMS_IN_SUMMARY]],
            "unmatched_declared_actions": list(
                self.unmatched_declared_actions[:MAX_ITEMS_IN_SUMMARY]
            ),
            "unexpected_observed_events": [
                e.to_dict() for e in self.unexpected_observed_events[:MAX_ITEMS_IN_SUMMARY]
            ],
            "notes": list(self.notes),
        }


def _first_present(source: dict[str, Any] | None, *keys: str) -> Any | None:
    """dict에서 여러 후보 key 중 처음으로 존재하는(None이 아닌) 값을 찾는다.

    key는 대소문자를 구분하지 않고 비교한다(HTTP header 이름 관례를
    따르기 위함).
    """
    if not source:
        return None
    lowered = {str(k).lower(): v for k, v in source.items()}
    for key in keys:
        value = lowered.get(key.lower())
        if value is not None:
            return value
    return None


def _extract_action_id(entry: dict[str, Any]) -> str | None:
    """gateway event entry에서 action_id를 관대하게 추출한다."""
    candidates = [
        entry.get("action_id"),
        entry.get("parent_action_id"),
        _first_present(entry.get("attributes"), "action_id"),
        _first_present(entry.get("headers"), *_ACTION_ID_HEADER_CANDIDATES),
        _first_present(entry.get("request_headers"), *_ACTION_ID_HEADER_CANDIDATES),
    ]
    for candidate in candidates:
        if candidate:
            return str(candidate)
    return None


def _extract_method(entry: dict[str, Any]) -> str | None:
    method = entry.get("method")
    if method:
        return str(method).upper()
    request = entry.get("request")
    if isinstance(request, dict) and request.get("method"):
        return str(request["method"]).upper()
    return None


def _extract_url(entry: dict[str, Any]) -> str | None:
    for key in ("url", "path", "target_url"):
        value = entry.get(key)
        if value:
            return str(value)
    request = entry.get("request")
    if isinstance(request, dict):
        for key in ("url", "path"):
            value = request.get(key)
            if value:
                return str(value)
    return None


def _extract_status_code(entry: dict[str, Any]) -> int | None:
    value = entry.get("status_code")
    if value is not None:
        try:
            return int(value)
        except (TypeError, ValueError):
            return None
    response = entry.get("response")
    if isinstance(response, dict) and response.get("status_code") is not None:
        try:
            return int(response["status_code"])
        except (TypeError, ValueError):
            return None
    return None


def _gateway_event_from_json_line(
    entry: dict[str, Any], line_number: int
) -> GatewayEvent:
    """JSON으로 파싱된 한 줄(dict)로부터 GatewayEvent를 만든다."""
    gateway_event_id = str(
        entry.get("gateway_event_id")
        or entry.get("event_id")
        or entry.get("id")
        or f"gateway_line_{line_number:06d}"
    )
    return GatewayEvent(
        gateway_event_id=gateway_event_id,
        action_id=_extract_action_id(entry),
        method=_extract_method(entry),
        url=_extract_url(entry),
        status_code=_extract_status_code(entry),
        request_headers=entry.get("headers") or entry.get("request_headers") or {},
        response_headers=entry.get("response_headers") or {},
        timestamp=entry.get("timestamp") or entry.get("time"),
        source_line_number=line_number,
        raw=entry,
        run_id=entry.get("run_id"),
        request_id=entry.get("request_id"),
        source=entry.get("source"),
        independent=entry.get("independent") if isinstance(entry.get("independent"), bool) else None,
        observed_by=entry.get("observed_by"),
        correlation_method=entry.get("correlation_method"),
        observation_status=entry.get("observation_status"),
    )


def load_gateway_events(events_file: str) -> tuple[list[GatewayEvent], list[str]]:
    """JSONL 형식의 Gateway events 파일을 읽어 GatewayEvent 목록을 만든다.

    반환값은 (events, parse_error_notes) 튜플이다. 개별 줄이
    JSON으로 파싱되지 않으면 그 줄은 건너뛰고 `parse_error_notes`에
    한 줄 메모를 남길 뿐, 전체 로딩을 중단하지 않는다. 파일 자체를
    열 수 없으면(`FileNotFoundError`/`OSError`) 이 함수가 예외를
    그대로 전파한다 — 호출자(`correlate_gateway_events()`)가 그
    경우를 `unavailable`/`error`로 구분해 처리한다.
    """
    events: list[GatewayEvent] = []
    notes: list[str] = []

    with open(events_file, encoding="utf-8") as handle:
        for line_number, raw_line in enumerate(handle, start=1):
            stripped = raw_line.strip()
            if not stripped:
                continue
            try:
                entry = json.loads(stripped)
            except json.JSONDecodeError as exc:
                notes.append(f"line {line_number}: JSON 파싱 실패 ({exc}), 건너뜀.")
                continue
            if not isinstance(entry, dict):
                notes.append(f"line {line_number}: JSON object가 아니라 건너뜀.")
                continue
            events.append(_gateway_event_from_json_line(entry, line_number))

    return events, notes


def _normalize_url_for_comparison(url: str | None) -> str | None:
    """스킴/호스트 차이를 무시하고 path+query만으로 비교하기 위한 정규화.

    Agent가 선언한 declared_url은 절대 URL(`http://host/path`)이고,
    Gateway가 관측한 observed_url은 path만(`/path`)일 수 있다 — 이
    함수는 그 차이 때문에 실제로는 같은 요청인데 url_mismatch로
    잘못 분류되지 않도록 path+query만 비교 기준으로 삼는다.

    같은 문자를 퍼센트 인코딩으로 쓴 차이(`'` 와 `%27`)도 같은 요청이다: 선언과 관측은 디코딩한 값으로 비교한다.
    경로, 파라미터 이름, 값, 순서가 다르면 그대로 다른 요청이다.
    """
    if not url:
        return None
    # 절대 URL이면 "://" 다음 첫 "/"부터를 path로 취급한다.
    if "://" in url:
        after_scheme = url.split("://", 1)[1]
        slash_index = after_scheme.find("/")
        if slash_index == -1:
            return "/"
        url = after_scheme[slash_index:]
    path, separator, query = url.partition("?")
    decoded_query = parse_qsl(query, keep_blank_values=True) if separator else []
    return unquote(path) + ("?" + repr(decoded_query) if separator else "")


def correlate_gateway_events(
    declared_actions: list[dict[str, Any]],
    *,
    enabled: bool,
    events_file: str | None,
) -> GatewayCorrelationSummary:
    """Agent가 선언한 action 목록과 Gateway events.jsonl을 대조한다.

    `declared_actions`는 `{"action_id": ..., "method": ..., "url": ...}`
    형태의 dict 목록을 기대한다(Runtime이 실제 실행 시점에 수집한다).

    규칙:
    - `enabled`가 False이면 -> `status=disabled`, 아무 것도 읽지 않는다.
    - `enabled`가 True이지만 `events_file`이 없거나(None/빈 문자열)
      파일이 존재하지 않으면 -> `status=unavailable`. 이 경우
      Runtime은 절대 실패하지 않는다.
    - 파일이 존재하지만 읽는 도중 예외가 발생하면(권한 문제 등) ->
      `status=error`, 예외 메시지를 notes에 남긴다.
    - 정상적으로 읽었으면 -> `status=completed`이며, action_id 기준으로
      declared_actions와 GatewayEvent를 대조한다.
    """
    if not enabled:
        return GatewayCorrelationSummary(enabled=False, status=STATUS_DISABLED)

    if not events_file or not Path(events_file).is_file():
        return GatewayCorrelationSummary(
            enabled=True,
            status=STATUS_UNAVAILABLE,
            gateway_events_file=events_file,
            declared_action_count=len(declared_actions),
            notes=["gateway events file이 지정되지 않았거나 존재하지 않습니다."],
        )

    try:
        events, parse_notes = load_gateway_events(events_file)
    except OSError as exc:
        return GatewayCorrelationSummary(
            enabled=True,
            status=STATUS_ERROR,
            gateway_events_file=events_file,
            declared_action_count=len(declared_actions),
            notes=[f"gateway events file을 읽는 중 오류가 발생했습니다: {exc}"],
        )

    events_by_action_id: dict[str, GatewayEvent] = {}
    for event in events:
        if event.action_id and event.action_id not in events_by_action_id:
            events_by_action_id[event.action_id] = event

    matches: list[GatewayCorrelationMatch] = []
    unmatched_declared_actions: list[dict[str, Any]] = []
    matched_count = 0
    mismatch_count = 0

    declared_action_ids = {
        d.get("action_id") for d in declared_actions if d.get("action_id")
    }

    for declared in declared_actions:
        action_id = declared.get("action_id")
        declared_method = declared.get("method")
        declared_url = declared.get("url")

        gateway_event = events_by_action_id.get(action_id) if action_id else None

        if gateway_event is None:
            matches.append(
                GatewayCorrelationMatch(
                    action_id=action_id,
                    declared_method=declared_method,
                    declared_url=declared_url,
                    observed_method=None,
                    observed_url=None,
                    observed_status_code=None,
                    gateway_event_id=None,
                    match_status=MATCH_STATUS_UNMATCHED_DECLARED,
                    notes=["Gateway events에서 이 action_id를 찾지 못했습니다."],
                )
            )
            unmatched_declared_actions.append(dict(declared))
            continue

        gateway_event.matched = True

        method_matches = (
            declared_method is not None
            and gateway_event.method is not None
            and declared_method.upper() == gateway_event.method.upper()
        )
        url_matches = _normalize_url_for_comparison(
            declared_url
        ) == _normalize_url_for_comparison(gateway_event.url)

        if method_matches and url_matches:
            match_status = MATCH_STATUS_MATCHED
            matched_count += 1
        elif not method_matches:
            match_status = MATCH_STATUS_METHOD_MISMATCH
            mismatch_count += 1
        else:
            match_status = MATCH_STATUS_URL_MISMATCH
            mismatch_count += 1

        matches.append(
            GatewayCorrelationMatch(
                action_id=action_id,
                declared_method=declared_method,
                declared_url=declared_url,
                observed_method=gateway_event.method,
                observed_url=gateway_event.url,
                observed_status_code=gateway_event.status_code,
                gateway_event_id=gateway_event.gateway_event_id,
                match_status=match_status,
            )
        )

    unexpected_observed_events: list[GatewayEvent] = []
    missing_action_id_count = 0
    for event in events:
        if event.action_id is None:
            missing_action_id_count += 1
            continue
        if event.action_id not in declared_action_ids:
            unexpected_observed_events.append(event)
            matches.append(
                GatewayCorrelationMatch(
                    action_id=event.action_id,
                    declared_method=None,
                    declared_url=None,
                    observed_method=event.method,
                    observed_url=event.url,
                    observed_status_code=event.status_code,
                    gateway_event_id=event.gateway_event_id,
                    match_status=MATCH_STATUS_UNEXPECTED_OBSERVED,
                    notes=[
                        "Gateway가 관측했지만 Agent가 선언한 action_id 목록에 없습니다."
                    ],
                )
            )

    notes = list(parse_notes)
    if missing_action_id_count:
        notes.append(
            f"{missing_action_id_count}개의 gateway event에 action_id가 없어 "
            "correlation 대상에서 제외되었습니다(예: 수동 curl 요청)."
        )

    return GatewayCorrelationSummary(
        enabled=True,
        status=STATUS_COMPLETED,
        gateway_events_file=events_file,
        declared_action_count=len(declared_actions),
        observed_event_count=len(events),
        matched_count=matched_count,
        unmatched_declared_count=len(unmatched_declared_actions),
        unexpected_observed_count=len(unexpected_observed_events),
        mismatch_count=mismatch_count,
        missing_action_id_count=missing_action_id_count,
        matches=matches,
        unmatched_declared_actions=unmatched_declared_actions,
        unexpected_observed_events=unexpected_observed_events,
        notes=notes,
    )


class GatewayHttpCorrelationAdapter:
    """Correlate HTTP wire/effect records with gateway observations."""

    domain = "http"

    def correlate(
        self,
        effect_records: Iterable[Mapping[str, Any]],
        **context: Any,
    ) -> GatewayCorrelationSummary:
        if context.get("accounting_complete") is False:
            raise ValueError("incomplete effect evidence accounting")
        declared_actions: list[dict[str, Any]] = []
        for record in effect_records:
            if record.get("record_kind") != "wire_effect":
                continue
            if record.get("domain") != self.domain:
                continue
            if "evidence_envelope" in record:
                validate_envelope_consistency(
                    record,
                    expected_run_id=context.get("run_id"),
                )
            action = record.get("action")
            if not isinstance(action, Mapping) or not action.get("method") or not action.get("url"):
                raise ValueError("malformed HTTP effect record")
            declared_actions.append(
                {
                    "action_id": record.get("action_id") or action.get("action_id"),
                    "method": action.get("method"),
                    "url": action.get("url"),
                }
            )
        return correlate_gateway_events(
            declared_actions,
            enabled=bool(context.get("enabled", False)),
            events_file=context.get("events_file"),
        )
