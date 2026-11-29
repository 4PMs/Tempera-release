"""Evidence-linked defensive analysis from ARTEX historical investigation.

Source: artex_kor@556495c52ce724f02858b02d0efd61af93dcac1b,
investigation/defensive.go and investigation/analyze.go (GNU AGPL v3).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import timedelta

from tempera_defense.investigation import (
    ENGINE_VERSION,
    Collection,
    Event,
    Scope,
    normalized_path,
)


@dataclass(frozen=True)
class Hypothesis:
    id: str
    title: str
    statement: str
    next_steps: tuple[str, ...]
    preconditions: tuple[str, ...] = ()
    required_logs: tuple[str, ...] = ()
    required_fields: tuple[str, ...] = ()
    hunt: str = ""
    benign_alternatives: tuple[str, ...] = ()


@dataclass(frozen=True)
class Plan:
    engine_version: str
    method: str
    family: str
    summary: str
    hypotheses: tuple[Hypothesis, ...]
    limitations: tuple[str, ...]


@dataclass(frozen=True)
class HypothesisResult:
    hypothesis_id: str
    status: str
    summary: str
    evidence_refs: tuple[str, ...]
    next_steps: tuple[str, ...]


@dataclass(frozen=True)
class TimelineEntry:
    timestamp: object
    evidence_ref: str
    event_id: str
    summary: str
    known_artex: bool


@dataclass(frozen=True)
class Signal:
    kind: str
    key: str
    summary: str
    evidence_refs: tuple[str, ...]


@dataclass
class Analysis:
    engine_version: str = ENGINE_VERSION
    summary: str = ""
    hypotheses: list[HypothesisResult] = field(default_factory=list)
    timeline: list[TimelineEntry] = field(default_factory=list)
    signals: list[Signal] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    next_steps: list[str] = field(default_factory=list)
    observed_count: int = 0
    known_artex_count: int = 0


def build_defensive_plan() -> Plan:
    return Plan(
        ENGINE_VERSION, "로그 근거 기반 독립 조사", "defensive",
        "선택한 대상·기간의 실제 로그에서 관측 행동과 정상 대안을 검토합니다.",
        (
            Hypothesis("path_access", "조사 범위의 접근 기록",
                       "로그에 기록된 접근을 확인합니다. 접근 기록만으로 공격이나 침해를 확정하지 않습니다.",
                       ("원본 이벤트와 승인된 작업 이력을 대조하세요.",),
                       required_logs=("선택한 대상의 요청·감사 로그",),
                       required_fields=("시각", "대상", "경로 또는 이벤트 종류"),
                       hunt="조사 대상·기간·경로와 일치하는 이벤트를 확인하고 등록된 ARTEX 검증 요청을 구분합니다.",
                       benign_alternatives=("정상 사용자 활동", "승인된 보안 점검", "운영·모니터링 작업")),
            Hypothesis("multi_path", "동일 로그 출처의 요청 흐름",
                       "동일 출처·대상·세션 또는 출발지의 여러 경로 요청을 검토합니다. 동일 IP만으로 동일 행위자를 확정하지 않습니다.",
                       ("세션·계정·운영 이력으로 요청 흐름을 검토하세요.",),
                       required_logs=("웹 요청·세션 로그",),
                       required_fields=("시각", "대상", "경로", "세션 또는 출발지"),
                       hunt="같은 출처에서 10분 내 서로 다른 경로 요청을 확인하고 정상 리소스 로딩과 대조합니다.",
                       benign_alternatives=("정상 브라우저 요청", "NAT·공유 프록시", "승인된 점검")),
            Hypothesis("additional_evidence", "경보와 후속 활동의 근거",
                       "경보 자체와 공격 성공은 구분합니다. 인증·호스트·네트워크 활동은 해당 원본 로그가 있을 때 검토합니다.",
                       ("없는 로그를 추정하지 말고 필요한 자료를 확보하세요.",),
                       required_logs=("경보 원본", "필요한 인증·호스트·네트워크 로그"),
                       required_fields=("시각", "대상", "이벤트 종류", "계정 또는 세션"),
                       hunt="원본 경보를 확인하고 필요한 추가 로그와 조사 범위를 기록합니다.",
                       benign_alternatives=("탐지 오탐", "승인된 관리 작업")),
        ),
        ("이 기록은 취약점 진단 없이 시작한 독립 방어 조사입니다.",
         "정적 분석은 범위 내 이벤트와 제한된 요청 흐름을 정리하며 침해 여부를 확정하지 않습니다.",
         "AI 조사는 별도로 시작하며 허용 범위 안의 읽기 전용 근거만 사용합니다."),
    )


def analyze(plan: Plan, scope: Scope, collection: Collection) -> Analysis:
    result = Analysis(limitations=[
        *collection.warnings,
        "관측된 이벤트는 침해 확정이 아닙니다. 검색 결과가 없어도 조사 범위 밖의 공격을 배제할 수 없습니다.",
        "HTTP 상태 코드·허용 조치만으로 파일 전달, 코드 실행, 계정 탈취 또는 차단 성공을 판정하지 않습니다.",
    ])
    events = sorted(collection.events, key=lambda event: (event.timestamp, event.ref))
    path_refs: list[str] = []
    groups: dict[str, list[Event]] = {}
    missing_identity = missing_completion = 0
    for event in events:
        label = ("기록된 경로: " + event.path if event.path else
                 "경로가 없는 대상 관련 이벤트 — 추가 필드 검토 필요")
        if event.known_artex:
            label = "알려진 ARTEX 검증 표식 · " + label
            result.known_artex_count += 1
        result.timeline.append(TimelineEntry(event.timestamp, event.ref, event.id,
                                             label, event.known_artex))
        if event.known_artex:
            continue
        result.observed_count += 1
        missing_identity += int(not (event.session or event.source_ip))
        missing_completion += int(event.response_complete is None or event.bytes is None)
        if not event.path:
            continue
        path_refs.append(event.ref)
        if event.event_kind in ("alert", "경보") or event.source_ambiguous:
            continue
        identity = ("session=" + event.session if event.session else
                    "source_ip=" + event.source_ip if event.source_ip else "")
        if not identity:
            continue
        source = event.source or event.file_name
        target = (event.target or scope.target).lower()
        key = json.dumps([source, target, identity], ensure_ascii=False,
                         separators=(",", ":"))
        groups.setdefault(key, []).append(event)
    if missing_identity:
        result.limitations.append(f"이벤트 {missing_identity}건에 세션·출발지가 없어 요청 흐름을 묶을 수 없습니다.")
    if missing_completion:
        result.limitations.append(f"이벤트 {missing_completion}건에 응답 완료·전송 바이트 자료가 모두 갖춰지지 않아 실제 전달 범위를 판단할 수 없습니다.")
    if result.known_artex_count:
        result.limitations.append("저장된 ARTEX 실행 UUID와 일치한 표식은 타임라인에 별도 표시하고 의심 흐름에서 제외했습니다. 헤더 표식 자체는 요청자의 신원을 인증하지 않습니다.")
    sequence_refs: list[str] = []
    overflow = False
    for key in sorted(groups):
        group = groups[key]
        for start, first in enumerate(group):
            paths: set[str] = set()
            refs: list[str] = []
            ids: set[str] = set()
            for event in group[start:]:
                if event.timestamp > first.timestamp + timedelta(minutes=10):
                    break
                path = normalized_path(event.path)
                base = scope.path_prefix.rstrip("/")
                if path in (base, base + "/") or event.id in ids:
                    continue
                ids.add(event.id)
                if path:
                    paths.add(path)
                    refs.append(event.ref)
            if len(paths) < 2:
                continue
            if len(result.signals) >= 50:
                overflow = True
                break
            shown_key = " · ".join(json.loads(key))
            result.signals.append(Signal(
                "multi_path_requests", shown_key,
                f"동일 로그 출처·대상·세션 또는 출발지에서 10분 이내 서로 다른 경로 {len(paths)}개에 대한 이벤트가 관측됐습니다. 정상 리소스 로딩·공유 IP도 가능한 설명입니다.",
                tuple(refs),
            ))
            sequence_refs.extend(refs)
            break
    if overflow:
        result.limitations.append("요청 흐름 표시 한도 50개를 초과했습니다. 기간·경로를 좁혀 추가 조사하세요.")
    for hypothesis in plan.hypotheses:
        status = "manual_review"
        summary = "이 후속 가설은 별도 로그와 성립 조건을 확인해야 합니다. 현재 자동 분석으로 검증하지 않았습니다."
        refs: tuple[str, ...] = ()
        if hypothesis.id == "path_access":
            if path_refs:
                status, refs = "observed", tuple(path_refs)
                summary = f"선택한 자산·기간·경로 범위에서 이벤트 {len(path_refs)}건을 관측했습니다. 경로 기록만으로 악용 성공을 판단하지 않습니다."
            elif not collection.complete:
                status, summary = "insufficient_data", "수집 범위 또는 파싱에 공백이 있어 미관측 결론을 내릴 수 없습니다."
            elif result.observed_count:
                status, summary = "insufficient_data", "대상 이벤트는 있으나 요청 경로가 없어 취약 경로 접근 여부를 확인할 수 없습니다."
            else:
                status, summary = "not_observed", "확인된 조사 범위에서 알려진 ARTEX 표식을 제외한 관련 경로 이벤트를 관측하지 못했습니다. 침해가 없었다는 뜻은 아닙니다."
        elif hypothesis.id == "multi_path":
            if sequence_refs:
                status, refs = "suspicious", tuple(sequence_refs)
                summary = "짧은 시간의 여러 경로 요청 흐름이 있어 검토가 필요합니다. 파일 수집 성공이나 동일 공격자를 확인한 것은 아닙니다."
            elif not collection.complete or missing_identity or result.observed_count > len(path_refs):
                status, summary = "insufficient_data", "수집 공백 또는 세션·출발지·경로 부족으로 다중 경로 요청 흐름을 충분히 평가할 수 없습니다."
            else:
                status, summary = "not_observed", "현재 범위에서 동일 로그 출처·대상·세션 또는 출발지의 10분 내 다중 경로 흐름을 관측하지 못했습니다."
        result.hypotheses.append(HypothesisResult(hypothesis.id, status, summary,
                                                  refs, hypothesis.next_steps))
    if scope.path_prefix in ("", "/"):
        result.limitations.append("특정 취약 경로가 지정되지 않았습니다. 자산 전체의 경로 관측이며 취약점과의 관련성은 별도 확인해야 합니다.")
    result.summary = f"조사 범위의 이벤트 {result.observed_count}건과 알려진 ARTEX 검증 표식 {result.known_artex_count}건을 분리했습니다. 침해 여부는 관측 근거와 추가 조사로 판단합니다."
    if not collection.complete:
        result.summary += " 수집에 공백이 있어 미관측을 확정할 수 없습니다."
        result.next_steps.append("수집 경고를 해결하고 같은 자산·기간의 증거를 다시 제출하세요.")
    if result.signals:
        result.next_steps.append("다중 경로 흐름의 정상 사용·승인된 점검 여부를 원본 로그와 운영 이력으로 대조하세요.")
    result.next_steps.extend(("가설별 성립 조건과 필요한 추가 로그를 확인하세요.",
                              "확인된 행동에 맞는 탐지 규칙을 검토한 뒤 기존 방어 검증에서 효과를 확인하세요."))
    return result
