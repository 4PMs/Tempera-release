"""Freeze and aggregate customer assessment results without starting or reviewing Runs."""

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, replace
from datetime import date
from hashlib import sha256
import json
from typing import Iterable

from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import customer_report as single
from ..roe.contract import PolicyContractError, verify_snapshot


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    customer: str = Field(min_length=1, max_length=255)
    start_date: date
    end_date: date
    engagement_id: str = Field(default="", max_length=255)
    scope_run_id: str = Field(default="", max_length=128, pattern=r"^[A-Za-z0-9_.:-]*$")

    @model_validator(mode="after")
    def validate_selection(self):
        if self.start_date > self.end_date:
            raise ValueError("시작일은 종료일 이전이어야 합니다.")
        if not self.engagement_id and not self.scope_run_id:
            raise ValueError("진단 ID 또는 합의 범위의 기준 실행 ID를 입력하세요.")
        return self


class ScopeError(ValueError):
    pass


@dataclass(frozen=True)
class Scope:
    customer: str
    environment: str
    engagement: str
    key: str
    description: str
    exclusions: str
    assets: tuple[str, ...]


@dataclass(frozen=True)
class Run:
    id: str
    scenario: str
    started: str
    revision: int
    scope: Scope
    assets: tuple[str, ...]
    state: str
    limits: tuple[str, ...]
    has_result: bool
    findings: tuple[single.Finding, ...]


@dataclass(frozen=True)
class Snapshot:
    environment: str
    customer: str
    start: str
    end: str
    engagement: str
    scope: Scope | None
    runs: tuple[Run, ...]
    limits: tuple[str, ...]

    @property
    def id(self):
        return _digest(asdict(self))


@dataclass(frozen=True)
class Scenario:
    name: str
    run_ids: tuple[str, ...]
    assets: tuple[str, ...]
    state: str
    finding_ids: tuple[str, ...]
    limits: tuple[str, ...]


@dataclass(frozen=True)
class LinkedFinding:
    finding: single.Finding
    run_ids: tuple[str, ...]
    scenarios: tuple[str, ...]
    origins: tuple[tuple[str, str], ...]
    review: str = ""


@dataclass(frozen=True)
class Counts:
    confirmed: int
    risk: tuple[int, ...]
    pending: int
    informational: int
    resolved: int
    actions: tuple[tuple[str, int], ...]


@dataclass(frozen=True)
class Aggregate:
    snapshot: Snapshot
    scenarios: tuple[Scenario, ...]
    findings: tuple[LinkedFinding, ...]
    counts: Counts


def _digest(value) -> str:
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _lines(items: Iterable[str]) -> tuple[str, ...]:
    return tuple(sorted(set(filter(None, items))))


def in_period(row: dict, start: str, end: str) -> bool:
    started = single._date(row.get("started_at"))
    finished = single._date(row.get("finished_at"))
    return bool(started and start <= started <= end and (not finished or started <= finished <= end))


def _scope(payload: dict, environment: str, selection: Selection) -> Scope | None:
    sources = payload["customer_sources"]
    run, doc = sources["run"], payload["doc"]
    if run.get("environment") != environment:
        return None
    policy = payload["environment_sources"]["policy"]
    if policy is not None:
        if not isinstance(policy, dict):
            return None
        try:
            verify_snapshot(policy)
        except PolicyContractError:
            return None
        company = policy.get("company_id")
        engagement = policy.get("engagement_id") or ""
        if company != selection.customer or policy.get("environment_id") != environment:
            return None
        if selection.engagement_id != engagement:
            return None
        compiled = policy.get("compiled_policy") or {}
        effective = (policy.get("composition") or {}).get("effective") or {}
        agreed = {key: compiled.get(key) for key in ("targets", "allowed", "forbidden", "scope", "functional_scope")}
        if not engagement and not any(agreed[key] for key in ("targets", "allowed", "scope", "functional_scope")):
            return None
        if not any(agreed.values()):
            agreed["policy_id"] = policy.get("policy_id")
        allowed = effective.get("allow") or {}
        denied = effective.get("deny") or {}
        assets = single._values([item for key in ("targets", "hosts", "networks", "paths", "asset_ids")
                                for item in allowed.get(key, []) if isinstance(item, str)])
        exclusions = single._values([item for key in ("targets", "hosts", "networks", "paths", "asset_ids")
                                     for item in denied.get(key, []) if isinstance(item, str)])
        return Scope(company, environment, engagement, _digest(agreed),
                     f"진단 {single.safe_text(engagement, 'ID 미확인')} · 교전 규칙 {single.safe_text(policy.get('policy_id'))}",
                     ", ".join(exclusions), assets)

    # Legacy linkage requires a saved, explicitly declared scope and period.
    if selection.engagement_id or not payload.get("persisted") or doc.get("customer", "").strip() != selection.customer:
        return None
    scope = doc.get("scope") or {}
    text = scope.get("text", "").strip()
    targets = _lines(item.strip() for item in scope.get("targets", []) if isinstance(item, str))
    excluded = scope.get("out_of_scope", "").strip()
    if not text or not targets or (scope.get("start_date"), scope.get("end_date")) != (
        selection.start_date.isoformat(), selection.end_date.isoformat()
    ):
        return None
    return Scope(selection.customer, environment, "", _digest((text, targets, excluded)),
                 single.safe_text(text), single.safe_text(excluded), single._values(list(targets)))


def _coverage(run: dict, report: single.CustomerReport) -> tuple[str, tuple[str, ...], bool]:
    assessment = run.get("assessment") or {}
    status = run.get("status")
    reason = assessment.get("termination_reason") or run.get("termination_reason")
    states = {state for _, state in report.checks}
    attempted = bool(states & {"완료", "부분 점검"})
    known_checks = bool(states - {single.UNMEASURED})
    finished = status in {"completed", "no_goal"}
    interrupted = status in single.BROKEN_RUNS or reason in single.TERMINATION
    withheld = assessment.get("conclusion") in {"inconclusive", "blocked"} or assessment.get("review_status") == "rejected"
    if finished and not interrupted and not withheld and states == {"완료"}:
        state = "완료"
    elif attempted or (interrupted and type(run.get("steps")) is int and run["steps"] > 0):
        state = "부분 점검"
    elif states == {"미점검"} or (interrupted and run.get("steps") == 0 and not report.findings):
        state = "미점검"
    else:
        state = single.UNMEASURED

    limits = [report.coverage_note]
    if state != "완료":
        limits.extend(f"{name} ({value})" for name, value in report.checks if value != "완료")
        if not any(value != "완료" for _, value in report.checks) or state == single.UNMEASURED:
            limits.append("확인하지 못한 세부 범위는 기록에서 확인 불가")
    if outcome := single.ASSESSMENT.get(assessment.get("conclusion")):
        review = {"accepted": "승인", "rejected": "반려"}.get(assessment.get("review_status"), "검토 대기")
        limits.append(f"에이전트 평가 · {outcome} / 평가 검토 · {review}")
    if details := single.safe_text(assessment.get("limitations")):
        limits.append(f"기록된 제한 · {details}")
    return state, tuple(limits), known_checks or bool(report.findings) or bool(single.ASSESSMENT.get(assessment.get("conclusion")))


def freeze(environment: str, selection: Selection, payloads: Iterable[dict], *, limits: Iterable[str] = ()) -> Snapshot:
    start, end = selection.start_date.isoformat(), selection.end_date.isoformat()
    runs = []
    for payload in payloads:
        sources = payload["customer_sources"]
        row = sources["run"]
        actual = {**row, "finished_at": row.get("finished_at") or sources.get("finished_at")}
        if not in_period(actual, start, end) or row.get("status") in {"queued", "running", "starting", "pending"}:
            continue
        scope = _scope(payload, environment, selection)
        if scope is None:
            continue
        report = single.build(payload, sealed=payload["environment_sources"]["result"], match_sources=True)
        state, notes, has_result = _coverage(row, report)
        if not single._date(actual.get("finished_at")):
            notes += ("종료 일시 확인 불가 · 기간 대조는 기록된 실행 시작일을 사용했습니다.",)
        # Evidence references such as agent:1 are only unique within a Run.
        run_id = payload["run_id"]
        findings = tuple(replace(item, evidence=tuple(
            replace(fact, id=f"E-{_digest((run_id, fact.id))[:12].upper()}",
                    summary=f"{fact.summary}\n원본: {run_id} / {fact.id}") for fact in item.evidence
        )) for item in report.findings)
        runs.append(Run(run_id, single.safe_text(row.get("scenario"), single.UNKNOWN), row["started_at"],
                        payload.get("revision", 0), scope, report.assets, state, notes, has_result, findings))

    reference = next((item for item in runs if item.id == selection.scope_run_id), None)
    if selection.scope_run_id and reference is None:
        raise ScopeError("기준 실행에서 요청한 고객사·환경·진단 기간의 합의 범위를 확인할 수 없습니다.")
    if reference:
        runs = [item for item in runs if item.scope.key == reference.scope.key]
    elif len({item.scope.key for item in runs}) > 1:
        raise ScopeError("같은 진단 ID에 합의 범위가 여러 개 있습니다. 기준 실행 ID도 입력하세요.")
    runs.sort(key=lambda item: (item.started, item.id))
    scope = (reference or runs[0]).scope if runs else None
    return Snapshot(environment, selection.customer, start, end, selection.engagement_id, scope, tuple(runs), _lines(limits))


def _findings(runs: tuple[Run, ...]) -> tuple[LinkedFinding, ...]:
    groups = defaultdict(list)
    for run in runs:
        for finding in run.findings:
            key = (finding.source_id,) if finding.source_id else (run.id, finding.id)
            groups[key].append((run, finding))
    all_items = [(key, row[0][0], row[0][1]) for key, row in groups.items()]
    taken = {key[0] for key in groups if len(key) == 1}
    results = []
    for key, rows in sorted(groups.items()):
        items = [item for _, item in rows]
        seen_cwe = {item.cwe for item in items if item.cwe}
        assessed = {item.risk for item in items if item.confirmed and item.risk != single.UNRATED}
        conflict = len(seen_cwe) > 1 or any(
            left.assets and right.assets and set(left.assets).isdisjoint(right.assets)
            for i, left in enumerate(items) for right in items[i+1:]
        )
        ambiguous = any(item.state_reason == "동일 발견 여부를 확인해야 합니다." for item in items)
        if len(key) != 1:
            run, item = rows[0]
            ambiguous |= any(other_key != key and run.id != other_run.id and set(item.assets).intersection(other.assets)
                             and ((item.cwe and item.cwe == other.cwe) or item.title == other.title)
                             for other_key, other_run, other in all_items)
        prefer = next((item for item in reversed(items) if item.confirmed), None)
        if prefer is None:
            prefer = next((item for item in reversed(items) if item.evidence), items[-1])
        chosen = next((item for item in reversed(items) if item.confirmed and item.risk != single.UNRATED), prefer)
        state = single.PENDING if conflict or ambiguous else prefer.state
        review = "동일 취약점 연결 또는 기존 ID의 적용 범위를 확인하세요." if conflict or ambiguous else ""
        risk = single.UNRATED if len(assessed) > 1 else chosen.risk
        if len(assessed) > 1:
            review = " ".join(filter(None, (review, "서로 다른 위험도 기록의 적용 기준을 확인하세요.")))
        retest = next((item for item in reversed(items) if item.action != "기록 미확인"), prefer)
        resolved = state == single.CONFIRMED and retest.action == "조치 완료" and bool(retest.retest_note)
        id_ = key[0] if len(key) == 1 else prefer.id
        if len(key) != 1:
            while id_ in taken:
                id_ += "-" + _digest(key)[:6].upper()
            taken.add(id_)
        item = replace(prefer, id=id_, state=state, state_reason=review or prefer.state_reason,
                       risk=risk, rationale=single.UNRATED if len(assessed) > 1 else chosen.rationale,
                       references="위험도 판단 보류" if len(assessed) > 1 else chosen.references,
                       assets=_lines(asset for item in items for asset in item.assets),
                       evidence=tuple({fact.id: fact for item in items for fact in item.evidence}.values()),
                       action="조치 완료" if resolved else "재점검 대기" if retest.action == "조치 완료" else retest.action,
                       retest=retest.retest, retest_note=retest.retest_note)
        results.append(LinkedFinding(item, _lines(run.id for run, _ in rows), _lines(run.scenario for run, _ in rows),
                                     tuple(sorted((run.id, origin.id) for run, origin in rows)), review))
    return tuple(sorted(results, key=lambda item: item.finding.id))


def count(findings: Iterable[single.Finding]) -> Counts:
    findings = tuple(findings)
    confirmed = [item for item in findings if item.confirmed]
    risks = Counter(item.risk for item in confirmed)
    actions = Counter(item.action for item in findings if item.risk != single.INFORMATIONAL)
    return Counts(len(confirmed), tuple(risks[level] for level in single.RISK_LEVELS),
                  sum(item.state in {single.PENDING, single.NO_EVIDENCE} and item.risk != single.INFORMATIONAL for item in findings),
                  sum(item.risk == single.INFORMATIONAL for item in findings),
                  sum(item.action == "조치 완료" for item in confirmed), tuple(sorted(actions.items())))


def aggregate(snapshot: Snapshot) -> Aggregate:
    findings = _findings(snapshot.runs)
    grouped = defaultdict(list)
    for run in snapshot.runs:
        grouped[run.scenario].append(run)
    scenarios = []
    for name, runs in sorted(grouped.items()):
        run_ids = _lines(run.id for run in runs)
        states = {run.state for run in runs}
        state = next(iter(states)) if len(states) == 1 else (
            "부분 점검" if states & {"완료", "부분 점검"} else single.UNMEASURED
        )
        scenarios.append(Scenario(name, run_ids, _lines(asset for run in runs for asset in run.assets), state,
                                  tuple(item.finding.id for item in findings if set(item.run_ids).intersection(run_ids)),
                                  tuple(f"{run.id} · {' / '.join(run.limits)}" for run in runs)))
    return Aggregate(snapshot, tuple(scenarios), findings, count(item.finding for item in findings))
