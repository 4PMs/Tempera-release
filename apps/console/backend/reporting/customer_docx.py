"""Fill the packaged customer template without rebuilding its Word layout."""

from collections import Counter
from copy import deepcopy
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from lxml import etree

from .customer_report import CHECK_STATES, DOMAINS, INFORMATIONAL, NO_EVIDENCE, RISK_LEVELS, UNKNOWN, UNMEASURED, CustomerReport, Finding, safe_text
from .environment_report import Aggregate, LinkedFinding
from .environment_review import Reviewed


CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
TEMPLATE = Path(__file__).with_name("Tempera 기업 고객용 취약점 진단 보고서 템플릿.docx")
_WORD = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_NS = {"w": _WORD}
_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
_BODY_PART = "word/document.xml"
_FOOTER_PART = "word/footer1.xml"
_RELS_PART = "word/_rels/document.xml.rels"
_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
_OFFICE_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_REFERENCES = (
    ("중앙전파관리소 인터넷문자 등록 안내 가이드 붙임 21 · 국문 결과표 및 보완조치 확인", "https://www.crms.go.kr/lay1/S1T60C62/contents.do"),
    ("OWASP WSTG v4.2 Reporting · 경영진 요약, 발견 ID, 영향과 권고 및 재점검", "https://wstg.owasp.org/v4.2/5-Reporting/"),
    ("NIST SP 800-53A Rev. 5 · 점검 목적, 확인 범위 및 판정 증빙", "https://csrc.nist.gov/Pubs/sp/800/53/a/r5/final"),
    ("FedRAMP SAR 참고 사례 · 시나리오별 결과, 발견 목록 및 요약 대조", "https://demo.fedramp.gov/legacy/playbook/csp/authorization/sar/#things-to-consider"),
)


def _q(name: str) -> str:
    return f"{{{_WORD}}}{name}"


def _nodes(element, name: str):
    return element.findall(_q(name))


def _text(paragraph, value: str) -> None:
    """Replace a text slot while retaining its paragraph and first run's formatting."""
    runs = _nodes(paragraph, "r")
    run = runs[0] if runs else etree.SubElement(paragraph, _q("r"))
    for child in list(paragraph):
        if child.tag != _q("pPr") and child is not run:
            paragraph.remove(child)
    for child in list(run):
        if child.tag != _q("rPr"):
            run.remove(child)
    for pos, line in enumerate(value.split("\n")):
        if pos:
            etree.SubElement(run, _q("br"))
        node = etree.SubElement(run, _q("t"), {_SPACE: "preserve"})
        node.text = line


def _visible(element) -> str:
    return "".join(element.xpath(".//w:t/text()", namespaces=_NS))


def _keep_next(paragraph) -> None:
    properties = paragraph.find(_q("pPr"))
    if properties is None:
        properties = etree.Element(_q("pPr"))
        paragraph.insert(0, properties)
    keep = properties.find(_q("keepNext"))
    if keep is None:
        keep = etree.Element(_q("keepNext"))
        style = properties.find(_q("pStyle"))
        properties.insert(1 if style is not None else 0, keep)
    keep.set(_q("val"), "1")


def _cells(row, values: tuple) -> None:
    for cell, value in zip(_nodes(row, "tc"), values, strict=True):
        paragraphs = _nodes(cell, "p")
        _text(paragraphs[0], str(value))
        for extra in paragraphs[1:]:
            cell.remove(extra)


def _fill_table(table, values: list[tuple], *, keep_header: bool = True) -> None:
    rows = _nodes(table, "tr")
    first = int(keep_header)
    sample_rows = rows[first:]
    for row in sample_rows:
        table.remove(row)
    if keep_header:
        properties = rows[0].find(_q("trPr"))
        if properties is None:
            properties = etree.Element(_q("trPr"))
            rows[0].insert(0, properties)
        if properties.find(_q("tblHeader")) is None:
            etree.SubElement(properties, _q("tblHeader"))
    for index, record in enumerate(values):
        row = deepcopy(sample_rows[index % len(sample_rows)])
        _cells(row, record)
        table.append(row)


def _risk_table(report: CustomerReport) -> list[tuple]:
    confirmed = [item for item in report.findings if item.confirmed]
    rows = []
    for domain in (*DOMAINS, "합계"):
        group = confirmed if domain == "합계" else [item for item in confirmed if item.domain == domain]
        risks = Counter(item.risk for item in group)
        resolved = sum(item.action == "조치 완료" for item in group)
        rows.append((domain, *(risks[level] for level in RISK_LEVELS), len(group), resolved, len(group) - resolved))
    return rows


def _detail(block: list, item: Finding, linked: LinkedFinding | None = None) -> None:
    title, metadata, _, observation, evidence, _, impact, _, recommendation, _, evidence_table = block
    _text(title, f"{item.id} {item.title}")
    records = [
        ("영향 대상", ", ".join(item.assets) or UNKNOWN),
        ("확인 상태", f"{item.state} · {item.state_reason}"),
        ("위험도 및 근거", f"{item.risk} · {item.rationale}"),
        ("관련 기준 및 점수", item.references),
    ]
    if linked:
        records.extend([
            ("관련 시나리오 및 실행 ID", "\n".join((*linked.scenarios, *linked.run_ids))),
            ("재점검 결과", f"{item.retest} · {item.retest_note or UNKNOWN}"),
        ])
    _fill_table(metadata, records, keep_header=False)
    if linked:
        _keep_next(title)
        for paragraph in _nodes(metadata, "tr")[0].iter(_q("p")):
            _keep_next(paragraph)
    _text(observation, f"관찰 내용 {item.observation}")
    facts = ("\n".join(f"{fact.id} · {fact.summary.splitlines()[0]}" for fact in item.evidence) if linked else
             "\n".join(f"{fact.id} · {fact.summary}" for fact in item.evidence))
    _text(evidence, f"증빙 요약 {facts or NO_EVIDENCE}")
    _text(impact, item.impact)
    _text(recommendation, f"{item.recommendation}\n완료 기준 미확인")
    if item.evidence:
        _fill_table(evidence_table, [(fact.id, fact.observed_at, fact.summary) for fact in item.evidence])
        if linked:
            _widths(evidence_table, (2268, 2381, 4988))
    else:
        del block[-2:]


def _fill(document, report: CustomerReport, aggregate: Aggregate | None = None, reviewed: Reviewed | None = None) -> None:
    slots = list(document.find(_q("body")))
    # Offsets are structural slots in the bundled, byte-identical template.
    toc = (8, 9, 10, 11)
    chapters = (12, 26, 35, 51)
    if len(slots) != 64 or any(_visible(slots[a]) != _visible(slots[b]) for a, b in zip(toc, chapters, strict=True)):
        raise ValueError("unexpected customer report template layout")

    _text(slots[1], f"{report.customer}  {report.title}")
    _fill_table(slots[2], [
        ("수신", report.customer, "수행사", "Tempera"),
        ("진단 기간", report.period, "제출일", UNKNOWN),
        ("문서 번호", UNKNOWN, "버전", f"{report.version} · 검토본"),
        ("진단 구분", "재점검" if report.is_retest else UNKNOWN, "배포 등급", report.classification),
    ], keep_header=False)
    _fill_table(slots[4], report.history or [(report.version, report.report_date, report.work_status, report.lead)])
    _fill_table(slots[6], [
        ("수행사 작성", report.lead, UNKNOWN, UNKNOWN),
        ("수행사 검토", report.reviewer, UNKNOWN, UNKNOWN),
        ("고객사 확인", UNKNOWN, UNKNOWN, UNKNOWN),
        ("고객사 승인", UNKNOWN, UNKNOWN, "제출 승인 기록 없음 · 검토본"),
    ])

    listed = [item for item in report.findings if item.risk != INFORMATIONAL]
    confirmed = sorted((item for item in listed if item.confirmed), key=lambda item: RISK_LEVELS.index(item.risk))
    priorities = confirmed[:3] if aggregate else confirmed[:5]
    actions = [item for item in confirmed if item.action != "조치 완료"][:3] if aggregate else priorities
    impacts = [f"{item.id} · {'기록된 잠재 영향: ' if aggregate else ''}{item.impact}" for item in priorities if item.impact != UNKNOWN]
    important = "\n".join(f"{item.id} · {item.title}" for item in priorities)
    pending_items = [item for item in listed if not item.confirmed]
    waiting = "\n".join(f"{item.id} · {item.title} ({item.state})" for item in pending_items[:3]) if not priorities else ""
    _text(slots[14], "\n".join(filter(None, (
        report.execution_notice,
        f"진단 대상 {', '.join(report.assets) or UNKNOWN} · 확인 완료 {report.confirmed}건 · 확인 대기 {report.pending}건",
        important, waiting, " · ".join(filter(None, (report.executive, "별도 고객사 결정 기록 미확인"))),
    ))))
    prose = dict(reviewed.draft.prose) if reviewed else {}
    _text(slots[16], "\n".join(filter(None, (prose.get("impact"), *impacts))) or UNKNOWN)
    checks = Counter(result for _, result in report.checks)
    coverage_label = "전체" if aggregate else "계획"
    coverage = [f"{coverage_label} {len(report.checks)}건", *(f"{state} {checks[state]}건" for state in CHECK_STATES)]
    unit = "조회된 시나리오 기준   " if aggregate else "점검 항목 기준   "
    _text(slots[18], unit + ("   ".join(coverage) if report.checks else "   ".join(f"{state} {UNMEASURED}" for state in (coverage_label, *CHECK_STATES[:3]))))
    exceptions = [f"{state} · {', '.join(name for name, result in report.checks if result == state)}"
                  for state in CHECK_STATES[1:] if checks[state]]
    _text(slots[19], "\n".join(filter(None, (prose.get("limits"), report.coverage_note, *exceptions))))
    counts = f"기준일 {report.report_date}   집계 단위 고유 취약점 ID   확인 대기 {report.pending}건"
    if aggregate:
        counts += f"   정보성 관찰 {aggregate.counts.informational}건"
        _keep_next(slots[20])
        _keep_next(slots[21])
    _text(slots[21], counts)
    _fill_table(slots[22], _risk_table(report))
    _fill_table(slots[25], [(item.id, f"업무 영향 {item.impact}\n권고 조치 {item.recommendation}", item.owner, "미정")
                            for item in actions] or [(UNKNOWN, "우선 조치 및 고객사 결정 사항 미확인", "미지정", "미정")])

    _fill_table(slots[28], [
        ("목적 및 범위", report.scope),
        ("수행 및 연락처", f"수행 책임자 {report.lead} · 고객사 담당자 {UNKNOWN}"),
        ("점검 방법과 기준", "Tempera 실행 및 평가 검토 · 항목별 적용 기준은 상세 기록 참조"),
        ("제외 범위와 제약", f"{report.exclusions}\n{report.coverage_note}"),
    ], keep_header=False)
    scope_status = UNMEASURED
    if len(report.assets) == 1 and report.checks:
        scope_status = " · ".join(f"{state} {checks[state]}건" for state in CHECK_STATES if checks[state])
    _fill_table(slots[30], [(UNKNOWN, asset, report.environment, scope_status) for asset in report.assets]
                or [(UNKNOWN, UNKNOWN, report.environment, UNMEASURED)])
    _text(slots[33], "위험도는 상세 항목에 기록된 CVSS 점수에서 가져옵니다. 업무 영향과 기존 통제는 별도 기록으로 제시합니다.")

    no_result = aggregate is not None and not any(run.has_result for run in aggregate.snapshot.runs)
    no_list = "시나리오 결과 데이터 없음" if no_result else "기록된 취약점 없음"
    _fill_table(slots[37], [(item.id, item.title, ", ".join(item.assets) or UNKNOWN, item.state, item.risk, item.action)
                            for item in listed] or [("해당 없음", no_list, UNKNOWN, UNKNOWN, "미평가", "해당 없음")])
    prototype = slots[40:51]
    linked = {item.finding.id: item for item in aggregate.findings} if aggregate else {}
    for item in report.findings:
        block = [deepcopy(element) for element in prototype]
        _detail(block, item, linked.get(item.id))
        for element in block:
            slots[51].addprevious(element)
    if not report.findings:
        empty = deepcopy(slots[43])
        _text(empty, no_list if no_result else "기록된 취약점 또는 정보성 관찰 없음")
        slots[51].addprevious(empty)
    for element in prototype:
        element.getparent().remove(element)

    _fill_table(slots[53], [(item.id, f"{item.recommendation}\n완료 기준 미확인", item.owner, "미정", item.action)
                            for item in listed] or [("해당 없음", UNKNOWN, "미지정", "미정", "해당 없음")])
    _fill_table(slots[56], [(item.id, "미정", item.retest, item.retest_note or UNKNOWN) for item in listed]
                or [("해당 없음", "미정", "미실시", UNKNOWN)])
    residual = [item for item in confirmed if item.action != "조치 완료"]
    _fill_table(slots[59], [(item.id, item.impact, UNKNOWN, "미정") for item in residual]
                or [("해당 없음", UNKNOWN, UNKNOWN, "미정")])
    _text(slots[61], "Tempera 실행 리포트 및 취약점 검토 기록")
    if report.integration:
        _text(slots[61], "\n".join(f"{label}: {value}" for label, value in report.integration))
    if aggregate and reviewed:
        _environment_tables(slots, aggregate, reviewed)


def _widths(table, widths: tuple[int, ...]) -> None:
    for column, width in zip(_nodes(table.find(_q("tblGrid")), "gridCol"), widths, strict=True):
        column.set(_q("w"), str(width))
    for row in _nodes(table, "tr"):
        for cell, width in zip(_nodes(row, "tc"), widths, strict=True):
            cell.find(f"{_q('tcPr')}/{_q('tcW')}").set(_q("w"), str(width))


def _additional_table(prototype, headers: tuple, widths: tuple[int, ...], rows: list[tuple]):
    table = deepcopy(prototype)
    _widths(table, widths)
    _cells(_nodes(table, "tr")[0], headers)
    _fill_table(table, rows)
    return table


def _environment_tables(slots: list, report: Aggregate, reviewed: Reviewed) -> None:
    heading = deepcopy(slots[29])
    _text(heading, "시나리오별 점검 현황")
    slots[32].addprevious(heading)
    scenario_rows = [(f"{scenario.name}\n{', '.join(scenario.run_ids)}", ", ".join(scenario.assets) or UNKNOWN,
                      scenario.state, "\n".join(scenario.finding_ids) or "해당 없음", "\n".join(scenario.limits))
                     for scenario in report.scenarios]
    slots[32].addprevious(_additional_table(slots[53],
        ("시나리오명 / 실행 ID", "대상 자산", "점검 상태", "관련 취약점 ID", "제한 사항"),
        (2211, 1417, 1191, 1531, 3288), scenario_rows or [("결과 없음", UNKNOWN, UNMEASURED, "해당 없음", "선택 기준에 연결된 실행 없음")]))

    completed, remaining = [], []
    for issue in dict.fromkeys(issue for stage in reviewed.history for issue in stage):
        if issue not in reviewed.remaining:
            completed.append(issue)
    for issue in reviewed.remaining:
        remaining.append(issue)
    heading = deepcopy(slots[55])
    _text(heading, "보고서 검토 결과")
    slots[60].addprevious(heading)
    summary = deepcopy(slots[54])
    _text(summary, f"원본 스냅샷 {report.snapshot.id}\n수치 및 참조 ID 검사 통과 · 문장 수정 {reviewed.revisions}회 · 확인 필요 {len(remaining)}건")
    slots[60].addprevious(summary)
    issues = [(f"{state}\n{issue.location}", issue.problem, "\n".join(issue.evidence_ids) or "해당 없음", issue.requirement)
              for state, group in (("수정 반영", completed), ("확인 필요", remaining)) for issue in group]
    if issues:
        slots[60].addprevious(_additional_table(slots[56], ("수정 위치", "문제", "근거 ID", "수정 요구"),
                                               (2324, 2778, 1757, 2779), issues))


def _references(document, relations) -> None:
    body = document.find(_q("body"))
    source = body[-2]
    link = source.find(_q("hyperlink"))
    section = body[-1]
    if link is None:
        raise ValueError("the customer template reference link is missing")
    link = deepcopy(link)
    body.remove(source)
    for index, (label, url) in enumerate(_REFERENCES, 1):
        id_ = f"rIdEnvironmentReportReference{index}"
        etree.SubElement(relations, f"{{{_REL_NS}}}Relationship", Id=id_, Type=f"{_OFFICE_REL}/hyperlink",
                         Target=url, TargetMode="External")
        paragraph = deepcopy(source)
        paragraph.remove(paragraph.find(_q("hyperlink")))
        item = deepcopy(link)
        item.set(f"{{{_OFFICE_REL}}}id", id_)
        _text(item, label)
        paragraph.append(item)
        section.addprevious(paragraph)


def render(report: CustomerReport, *, aggregate: Aggregate | None = None, reviewed: Reviewed | None = None) -> bytes:
    """Preserve styles, geometry, relationships, and the template's page field."""
    output = BytesIO()
    with ZipFile(TEMPLATE) as source, ZipFile(output, "w") as target:
        document = etree.fromstring(source.read(_BODY_PART))
        footer = etree.fromstring(source.read(_FOOTER_PART))
        _fill(document, report, aggregate, reviewed)
        for node in footer.iter(_q("t")):
            if node.text:
                node.text = node.text.replace("[배포 등급]", report.classification)
        changes = {_BODY_PART: document, _FOOTER_PART: footer}
        if aggregate:
            relations = etree.fromstring(source.read(_RELS_PART))
            _references(document, relations)
            changes[_RELS_PART] = relations
        for part in source.infolist():
            content = etree.tostring(changes[part.filename], encoding="UTF-8", xml_declaration=True) if part.filename in changes else source.read(part)
            target.writestr(part, content)
    return output.getvalue()


def render_environment(aggregate: Aggregate, reviewed: Reviewed) -> bytes:
    snapshot = aggregate.snapshot
    scope = snapshot.scope
    prose = dict(reviewed.draft.prose)
    has_results = any(run.has_result for run in snapshot.runs)
    scope_text = scope.description if scope else "합의 범위 기록 확인 불가"
    if not scope and snapshot.engagement:
        scope_text = f"진단 ID {safe_text(snapshot.engagement)} · {scope_text}"
    held = set(reviewed.held_prose)
    findings = [replace(linked.finding, **{
        key: "판단 보류 · 증빙 확인 필요" for key in ("impact", "observation") if (linked.finding.id, key) in held
    }) for linked in aggregate.findings]
    report = CustomerReport(
        customer=safe_text(snapshot.customer, UNKNOWN), title="환경 종합 보안 진단 결과 보고서", classification="고객사 내부",
        period=f"{snapshot.start} ~ {snapshot.end} (KST)", report_date=snapshot.end,
        scope=f"환경 ID {safe_text(snapshot.environment, UNKNOWN)}\n{scope_text}",
        exclusions=(scope.exclusions or UNKNOWN) if scope else UNKNOWN,
        assets=tuple(sorted({asset for scenario in aggregate.scenarios for asset in scenario.assets} | set(scope.assets if scope else ()))),
        environment=safe_text(snapshot.environment, UNKNOWN), checks=[(scenario.name, scenario.state) for scenario in aggregate.scenarios],
        coverage_note="\n".join((f"실행 기록 {len(snapshot.runs)}건 · 결과 데이터 {'있음' if has_results else '없음'}", *snapshot.limits)),
        executive=prose["result"], lead="미지정", reviewer="미지정", work_status="종합 검토본",
        is_retest=False, version="환경 종합", history=[], findings=findings,
    )
    return render(report, aggregate=aggregate, reviewed=reviewed)
