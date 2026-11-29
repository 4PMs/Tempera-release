"""Check a frozen aggregate and revise only its customer-facing narrative."""

from collections import Counter
from dataclasses import dataclass, replace
import re
from typing import Awaitable, Callable

from . import customer_report as single
from .environment_report import Aggregate, Counts, count


@dataclass(frozen=True)
class Issue:
    location: str
    problem: str
    evidence_ids: tuple[str, ...]
    requirement: str


@dataclass(frozen=True)
class Slot:
    key: str
    location: str
    options: tuple[str, ...]
    evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class Draft:
    counts: Counts
    prose: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class Reviewed:
    draft: Draft
    revisions: int
    history: tuple[tuple[Issue, ...], ...]
    remaining: tuple[Issue, ...]
    held_prose: tuple[tuple[str, str], ...]


Writer = Callable[[tuple[Slot, ...], bool], Awaitable[dict[str, str]]]

_ASSERTED_HARM = re.compile(
    r"(?:모든|전체|전사|전량|무조건|항상).{0,28}(?:유출|탈취|침해|장악|마비|중단|안전|보안)"
    r"|(?:유출|탈취|장악|마비|서비스 중단)(?:을|를|이|가)?\s*(?:발생|확인|입증|보장|됩니다)"
    r"|\b(?:guaranteed|all (?:accounts|records|users) (?:were|are) (?:exposed|compromised))\b",
    re.I,
)


def slots(report: Aggregate) -> tuple[Slot, ...]:
    findings = tuple(item.finding.id for item in report.findings if item.finding.confirmed)
    runs = tuple(run.id for run in report.snapshot.runs)
    limited = tuple(key for scenario in report.scenarios if scenario.state != "완료" for key in scenario.run_ids)
    if not any(run.has_result for run in report.snapshot.runs):
        result = ("선택 범위에서 집계할 수 있는 시나리오 결과 데이터가 없습니다.",
                  "선택 범위의 시나리오 결과 데이터를 확인할 수 없어 집계 판단이 보류되었습니다.")
    elif findings:
        result = ("확인된 발견과 권고 조치를 아래에 정리했습니다.",
                  "상세 목록에서 확인된 발견과 권고 조치를 확인할 수 있습니다.")
    else:
        result = ("기록된 결과에서 확인을 완료한 취약점은 0건입니다. 확인 대기와 점검 제한은 아래에 표시했습니다.",
                  "확인 완료 집계는 0건입니다. 시나리오별 확인 범위와 확인 대기 현황을 함께 참고하십시오.")
    if limited or report.snapshot.limits or not runs:
        coverage = ("확인하지 못한 범위와 판단 한계는 점검 현황 및 시나리오 표에 표시했습니다.",
                    "시나리오 표에서 확인하지 못한 세부 범위와 판단 한계를 확인할 수 있습니다.")
    else:
        coverage = ("기록된 시나리오 점검 범위는 범위 표에 표시했습니다.",
                    "이 보고서가 다루는 시나리오 점검 범위는 범위 표에서 확인할 수 있습니다.")
    if any(item.finding.confirmed and item.finding.impact != single.UNKNOWN for item in report.findings):
        impact = ("기록된 업무 영향은 적용 조건과 영향을 받는 자산을 함께 검토해야 합니다.",)
    else:
        impact = ("확인된 업무 영향 기록이 없습니다.", "현재 기록에서 고객 업무 영향을 확인할 수 없습니다.")
    return (Slot("result", "경영진 요약 / 주요 발견", result, findings or runs),
            Slot("limits", "경영진 요약 / 점검 제한", coverage, limited or runs),
            Slot("impact", "경영진 요약 / 업무 영향", impact, findings))


def rule_issues(report: Aggregate, draft: Draft) -> tuple[Issue, ...]:
    issues = []
    details = {item.finding.id: item for item in report.findings}
    runs = {run.id: run for run in report.snapshot.runs}
    sources = {(run.id, item.id): item for run in report.snapshot.runs for item in run.findings}
    revised = count(item.finding for item in report.findings)
    if draft.counts != revised or report.counts != revised or sum(revised.risk) != revised.confirmed:
        issues.append(Issue("경영진 요약 / 집계", "확인 합계, 위험도 또는 조치 현황이 상세 목록과 다릅니다.",
                            tuple(details), "고정된 발견 목록에서 수치와 상태를 다시 계산하세요."))
    if len(details) != len(report.findings):
        issues.append(Issue("취약점 목록", "취약점 ID가 중복됩니다.", tuple(details), "상세 블록의 ID를 고유하게 연결하세요."))
    expected_runs = {run.id for run in report.snapshot.runs}
    listed_runs = [run_id for scenario in report.scenarios for run_id in scenario.run_ids]
    if len(listed_runs) != len(expected_runs) or set(listed_runs) != expected_runs:
        issues.append(Issue("진단 범위 / 시나리오 표", "시나리오 실행 참조가 누락되거나 중복됩니다.",
                            tuple(sorted(expected_runs)), "고정된 실행 목록과 표의 실행 ID를 대조하세요."))
    for scenario in report.scenarios:
        associated = {item.finding.id for item in report.findings if set(item.run_ids).intersection(scenario.run_ids)}
        if (set(scenario.finding_ids) != associated or len(scenario.finding_ids) != len(associated)
                or any(key not in runs or runs[key].scenario != scenario.name for key in scenario.run_ids)):
            issues.append(Issue("진단 범위 / " + scenario.name, "시나리오의 발견 ID 연결이 상세 목록과 다릅니다.",
                                scenario.run_ids, "시나리오의 실행 ID와 관련 발견 ID를 대조하세요."))
    for key, linked in details.items():
        finding = linked.finding
        source_runs = [runs[run_id] for run_id in linked.run_ids if run_id in runs]
        originals = [sources[origin] for origin in linked.origins if origin in sources]
        allowed_facts = {fact for item in originals for fact in item.evidence}
        if (not originals or len(originals) != len(linked.origins) or len(source_runs) != len(linked.run_ids)
                or set(linked.run_ids) != {run_id for run_id, _ in linked.origins}
                or any(item.source_id != finding.source_id for item in originals)
                or (finding.source_id and finding.id != finding.source_id)
                or set(linked.scenarios) != {run.scenario for run in source_runs}
                or set(finding.evidence) != allowed_facts
                or (finding.confirmed and not any(item.confirmed for item in originals))
                or (finding.action == "조치 완료" and (not finding.confirmed or not any(
                    item.retest == "해소" and item.action == "조치 완료" and item.retest_note for item in originals
                )))):
            issues.append(Issue("취약점 상세 / " + key, "실행, 증빙 또는 상태 근거를 고정된 원본에서 찾을 수 없습니다.",
                                (key, *linked.run_ids, *(fact.id for fact in finding.evidence)), "상세 필드를 연결된 원본에서 다시 확인하세요."))
    linked_sources = Counter(origin for link in report.findings for origin in link.origins)
    for run_id, id_ in sources:
        if linked_sources[(run_id, id_)] != 1:
            issues.append(Issue("취약점 상세 / " + id_, "원본 발견이 누락되거나 여러 상세 항목에 연결됩니다.",
                                (run_id, id_), "실행별 발견과 종합 취약점 ID의 연결을 대조하세요."))
    return tuple(issues)


def evidence_issues(report: Aggregate, draft: Draft) -> tuple[tuple[str, Issue], ...]:
    prose = dict(draft.prose)
    findings = []
    for slot in slots(report):
        if prose.get(slot.key) in slot.options:
            continue
        problem = {"limits": "기록된 점검 제한이 누락되었거나 문장에서 확인되지 않습니다.",
                   "impact": "업무 영향을 뒷받침하는 근거가 없거나 영향이 단정적으로 표현되었습니다.",
                   "result": "근거 없이 결과를 확정했거나 기록에 없는 주장이 포함되었습니다."}[slot.key]
        findings.append((slot.key, Issue(slot.location, problem, slot.evidence_ids, "검증된 설명 문장으로 수정하세요.")))
    return tuple(findings)


def _remaining(report: Aggregate) -> tuple[Issue, ...]:
    remaining = []
    for limit in report.snapshot.limits:
        remaining.append(Issue("진단 범위 / 원본 조회", limit, (), "조회 가능한 실행 이력과 합의 범위를 확인하세요."))
    if not any(run.has_result for run in report.snapshot.runs):
        remaining.append(Issue("진단 범위 / 결과 데이터", "집계할 수 있는 결과 데이터를 확인하지 못했습니다.",
                               tuple(run.id for run in report.snapshot.runs), "진단 범위와 결과 저장 여부를 확인하세요."))
    for linked in report.findings:
        finding = linked.finding
        issue = linked.review or (finding.state_reason if finding.state in {single.PENDING, single.NO_EVIDENCE} else "")
        refs = (finding.id, *linked.run_ids, *(fact.id for fact in finding.evidence))
        if issue:
            remaining.append(Issue("취약점 상세 / " + finding.id, issue, refs, "증빙 또는 기존 검토 기록을 확인하세요."))
        if finding.confirmed and finding.risk == single.UNRATED:
            remaining.append(Issue("취약점 위험도 / " + finding.id, "위험도 산정 기록이 확인되지 않습니다.", refs,
                                   "기존 평가 근거를 확인한 뒤 위험도를 판정하세요."))
    return tuple(remaining)


def _recorded_prose(report: Aggregate) -> tuple[tuple[str, str, Issue], ...]:
    issues = []
    for linked in report.findings:
        item = linked.finding
        refs = (item.id, *linked.run_ids, *(fact.id for fact in item.evidence))
        for field, label in (("impact", "업무 영향"), ("observation", "관찰 내용")):
            if _ASSERTED_HARM.search(getattr(item, field)):
                issues.append((item.id, field, Issue(
                    f"취약점 상세 / {item.id} / {label}",
                    "저장된 설명이 단정적으로 표현되어 있으며 고객용 증빙으로 발생 사실이나 전체 범위를 확인할 수 없습니다.",
                    refs, "확인된 관찰과 잠재 영향을 구분하고, 발생 사실을 표시하려면 고객 공유용 증빙을 추가하세요.",
                )))
    return tuple(issues)


async def review(report: Aggregate, writer: Writer | None = None, *, draft: Draft | None = None) -> Reviewed:
    allowed = slots(report)
    baseline = {slot.key: slot.options[0] for slot in allowed}
    if draft is None:
        prose = (await writer(allowed, False)) if writer else baseline
        draft = Draft(report.counts, tuple((key, prose.get(key, "")) for key in baseline))
    history = []
    revisions = 0
    previous = ()
    while True:
        invalid = rule_issues(report, draft)
        if invalid:
            raise ValueError("환경 종합 보고서의 원본 대조에 실패했습니다: " + ", ".join(issue.location for issue in invalid))
        flags = evidence_issues(report, draft)
        if not flags:
            break
        history.append(tuple(issue for _, issue in flags))
        if revisions == 2 or flags == previous:
            # The review copy uses the last verified wording and retains the unresolved feedback.
            prose = dict(draft.prose)
            prose.update((key, baseline[key]) for key, _ in flags)
            draft = replace(draft, prose=tuple(prose.items()))
            if rule_issues(report, draft) or evidence_issues(report, draft):
                raise ValueError("환경 종합 보고서의 대체 문장 확인에 실패했습니다.")
            break
        previous = flags
        keys = {key for key, _ in flags}
        requested = tuple(slot for slot in allowed if slot.key in keys)
        replacements = await writer(requested, True) if writer else baseline
        prose = dict(draft.prose)
        prose.update((key, replacements.get(key, "")) for key in keys)
        draft = replace(draft, prose=tuple(sorted(prose.items())))
        revisions += 1
    held = _recorded_prose(report)
    return Reviewed(draft, revisions, tuple(history),
                    (*_remaining(report), *(issue for _, issue in flags), *(issue for _, _, issue in held)),
                    tuple((id_, field) for id_, field, _ in held))
