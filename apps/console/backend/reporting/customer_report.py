"""Map one Console report and its evidence to a customer-facing assessment."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import datetime
from zoneinfo import ZoneInfo

from ..runs.proof import verify_proof_bundle
from ..security import cvss


UNKNOWN = "미확인"
UNMEASURED = "확인 불가"
NO_EVIDENCE = "증빙 미확인"
PENDING = "검토 중"
CONFIRMED = "확인 완료"
UNRATED = "미평가"
INFORMATIONAL = "정보성"
CHECK_STATES = ("완료", "부분 점검", "미점검", UNMEASURED)
RISK_LEVELS = ("치명", "높음", "중간", "낮음", UNRATED)
DOMAINS = ("웹·API", "서버·OS", "네트워크·보안장비", "DB·클라우드·기타")
BROKEN_RUNS = {"failed", "stopped", "interrupted", "invalid", "partial", "cancelled", "error"}
RUN_STATUS = {"completed": "완료", "no_goal": "완료", "failed": "실패", "stopped": "중지",
              "interrupted": "중단", "invalid": "무효", "partial": "부분 완료", "cancelled": "취소",
              "running": "실행 중", "queued": "대기 중", "error": "오류"}
TERMINATION = {"operator_stopped": "운영자 중지", "budget_exhausted": "실행 한도 소진",
               "policy_blocked": "교전 규칙으로 차단", "system_error": "시스템 오류",
               "system_interrupted": "시스템 중단", "agent_blocked": "에이전트 실행 차단"}
ASSESSMENT = {"finding_confirmed": "취약점 발견 보고", "no_finding": "발견 없음 보고",
              "inconclusive": "결론 보류", "blocked": "조사 차단"}
CWE_TITLES = {"CWE-20": "입력값 검증 미흡", "CWE-22": "파일 경로 제한 미흡", "CWE-79": "크로스 사이트 스크립팅",
              "CWE-89": "SQL 구문과 입력 데이터 분리 미흡", "CWE-200": "인가되지 않은 정보 노출",
              "CWE-287": "인증 검증 미흡", "CWE-352": "교차 사이트 요청 위조 방어 미흡",
              "CWE-502": "신뢰할 수 없는 데이터 역직렬화", "CWE-552": "인가되지 않은 파일 또는 디렉터리 접근",
              "CWE-601": "외부 주소로의 이동 제한 미흡", "CWE-639": "개체 접근 권한 확인 미흡",
              "CWE-862": "인가 검증 누락", "CWE-918": "서버 측 요청 대상 제한 미흡"}

_SECRET_LINE = re.compile(r"(?im)^(\s*(?:authorization|proxy-authorization|cookie|set-cookie)\s*:\s*)[^\n]*")
_SECRET_VALUE = re.compile(
    r"(?i)(\b(?:[\w-]*(?:password|passwd|secret|token|cookie|authorization|api[_-]?key|"
    r"private[_-]?key|session[_-]?id)[\w-]*)\b[\"']?\s*[:=]\s*)"
    r"(?:\"[^\"\n]*\"|'[^'\n]*'|[^\s,;}&]+)"
)
_PRIVATE_KEY = re.compile(r"-----BEGIN [^-\r\n]*PRIVATE KEY-----.*?-----END [^-\r\n]*PRIVATE KEY-----", re.S)
_URL_USERINFO = re.compile(r"(https?://)[^\s/@]+@", re.I)
_BEARER = re.compile(r"\b(?:Bearer|Basic)\s+[A-Za-z0-9._~+/=-]+", re.I)
_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b")
_BAD_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
_PUBLIC_ID = re.compile(r"[A-Za-z0-9_.:-]{1,128}\Z")
_SPECIFIC_REF = re.compile(r"(?:agent|browser):[0-9]+\Z")
_KOREAN = re.compile(r"[가-힣]")
_IDENTIFIERS = re.compile(r"(?:CWE-\d+|CVE-\d{4}-\d+|WSTG-[A-Z0-9-]+)\Z")


def simulation_notice(run: dict) -> str:
    if run.get("status") == "completed" and run.get("termination_reason") == "simulation_complete":
        return "모의 실행 완료 · 모델 호출 0건 · 대상 요청 0건"
    return ""


def safe_text(value: object, fallback: str = "") -> str:
    """Mask recognized credential patterns in report prose. Evidence uses a stricter allowlist."""
    if not isinstance(value, str) or not value.strip():
        return fallback
    text = _BAD_XML.sub("", value).strip()
    text = _PRIVATE_KEY.sub("[가림]", text)
    text = _BEARER.sub("[가림]", text)
    text = _SECRET_LINE.sub(r"\1[가림]", text)
    text = _SECRET_VALUE.sub(r"\1[가림]", text)
    return _JWT.sub("[가림]", _URL_USERINFO.sub(r"\1[가림]@", text)) or fallback


def _normal(value: object) -> str:
    return " ".join(value.casefold().split()) if isinstance(value, str) else ""


def _values(items: list | None) -> tuple[str, ...]:
    return tuple(dict.fromkeys(value for item in items or [] if (value := safe_text(item))))


def _key_set(items: list | None) -> frozenset[str]:
    return frozenset(value for item in items or [] if (value := _normal(item)))


def _identifier(value: object) -> str:
    return value if isinstance(value, str) and _PUBLIC_ID.fullmatch(value) else ""


def _cwe(row: dict) -> str:
    return _identifier(row.get("cwe_id") or (row.get("cwe") or {}).get("id"))


def _date(value: object, *, timestamp: bool = False) -> str:
    if not isinstance(value, str) or not value:
        return ""
    try:
        if len(value) == 10:
            return datetime.fromisoformat(value).date().isoformat() if not timestamp else ""
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return ""
    if dt.tzinfo is None:
        return "" if timestamp else dt.date().isoformat()
    dt = dt.astimezone(ZoneInfo("Asia/Seoul"))
    return dt.strftime("%Y-%m-%d %H:%M:%S KST") if timestamp else dt.date().isoformat()


@dataclass(frozen=True)
class EvidenceFact:
    id: str
    observed_at: str
    summary: str


@dataclass(frozen=True)
class Finding:
    id: str
    title: str
    assets: tuple[str, ...]
    state: str
    state_reason: str
    domain: str
    risk: str
    rationale: str
    references: str
    observation: str
    evidence: tuple[EvidenceFact, ...]
    impact: str
    recommendation: str
    owner: str
    retest: str
    retest_note: str
    action: str
    source_id: str = ""
    cwe: str = ""

    @property
    def confirmed(self) -> bool:
        return self.state == CONFIRMED and self.risk != INFORMATIONAL


@dataclass
class CustomerReport:
    customer: str
    title: str
    classification: str
    period: str
    report_date: str
    scope: str
    exclusions: str
    assets: tuple[str, ...]
    environment: str
    checks: list[tuple[str, str]]
    coverage_note: str
    executive: str
    lead: str
    reviewer: str
    work_status: str
    is_retest: bool
    version: str
    history: list[tuple[str, str, str, str]]
    findings: list[Finding] = field(default_factory=list)
    execution_notice: str = ""
    integration: tuple[tuple[str, str], ...] = ()

    @property
    def confirmed(self) -> int:
        return sum(item.confirmed for item in self.findings)

    @property
    def pending(self) -> int:
        return sum(item.risk != INFORMATIONAL and item.state in {PENDING, NO_EVIDENCE} for item in self.findings)


def _coverage(doc: dict, derived: dict, run: dict, assessment: dict, *, saved: bool) -> list[tuple[str, str]]:
    seen: dict[tuple[str, str], str] = {}
    rows = []
    status = run.get("status")
    stop_reason = assessment.get("termination_reason") or run.get("termination_reason")
    incomplete = status in BROKEN_RUNS or stop_reason in TERMINATION
    no_steps = type(run.get("steps")) is int and run["steps"] == 0 and not derived.get("action_total")
    evaluated = status in {"completed", "no_goal"} and not incomplete
    automatic = {(_normal(item.get("group")), _normal(item.get("name"))): item
                 for item in derived.get("methodology_seed") or []}

    for item in doc.get("methodology") or []:
        key = (_normal(item.get("group")), _normal(item.get("name")))
        name = safe_text(item.get("name"))
        if not name:
            continue
        result = item.get("result")
        seed = automatic.get(key)
        authored = saved and (not seed or any(item.get(k) != seed.get(k) for k in ("result", "checked", "note")))
        checked = item.get("checked") is True
        attempted = result in {"confirmed", "observed", "candidate"} or (authored and checked and result != "unmeasured")
        if result == "planned" or (authored and not checked and not result) or (incomplete and no_steps):
            coverage = "미점검"
        elif attempted and (incomplete or result == "candidate"):
            coverage = "부분 점검"
        elif attempted and evaluated:
            coverage = "완료"
        else:
            coverage = UNMEASURED
        if key in seen and seen[key] != coverage:
            seen[key] = UNMEASURED
        elif key not in seen:
            seen[key] = coverage
            rows.append((key, name))
    return [(name, seen[key]) for key, name in rows]


def _entity_id(row: dict) -> str:
    return _identifier(row.get("finding_id") or row.get("id"))


def _matches(doc: dict, agent: dict, *, seeded: bool, match_sources: bool = False) -> bool:
    left_id, right_id = _entity_id(doc), _entity_id(agent)
    if left_id and right_id and left_id == right_id:
        return True
    if left_id and right_id and not seeded and not match_sources:
        return left_id == right_id
    if not _cwe(doc) or _cwe(doc) != _cwe(agent):
        return False
    left_refs, right_refs = (_key_set(row.get("evidence_refs")) for row in (doc, agent))
    left_assets, right_assets = (_key_set(row.get("affected_components")) for row in (doc, agent))
    same_title = bool(_normal(doc.get("title"))) and _normal(doc.get("title")) == _normal(agent.get("title"))
    if not right_refs or left_refs != right_refs:
        return False
    if same_title and not left_assets and not right_assets:
        # A Run's own agent finding carries no asset list, and neither does the report row seeded from it. Same CWE, same title and the
        # same evidence refs is the same finding; without this a saved report listed it twice, both rows "under review". The caller
        # still pairs only a unique match within this Run.
        return True
    if left_assets and left_assets == right_assets:
        return same_title or any(_SPECIFIC_REF.fullmatch(ref) for ref in left_refs)
    # The automatic draft carries the exact same finding title and refs. The
    # seed may also add goal targets that the submitted row did not include.
    return seeded and same_title and right_assets <= left_assets and (doc.get("proof") or {}).get("state") == "confirmed"


def _possible(doc: dict, agent: dict) -> bool:
    return bool((_cwe(doc) and _cwe(doc) == _cwe(agent)) or
                (_normal(doc.get("title")) and _normal(doc.get("title")) == _normal(agent.get("title"))))


def _merge_findings(docs: list[dict], agents: list[dict], *, saved: bool, match_sources: bool = False):
    """Match only within this customer report/Run and only when the pairing is unique."""
    matches = [[j for j, agent in enumerate(agents) if _matches(doc, agent, seeded=not saved, match_sources=match_sources)] for doc in docs]
    reverse = Counter(j for indices in matches for j in indices)
    used = set()
    for doc, indices in zip(docs, matches, strict=True):
        if len(indices) == 1 and reverse[indices[0]] == 1:
            j = indices[0]
            used.add(j)
            yield doc, agents[j], False
        else:
            yield doc, {}, any(_possible(doc, agent) for agent in agents)
    for j, agent in enumerate(agents):
        if j not in used:
            yield {}, agent, any(_possible(doc, agent) for doc in docs)


def _http_fact(id_: str, row: dict) -> EvidenceFact | None:
    attrs = row.get("attributes") if isinstance(row.get("attributes"), dict) else {}
    response = row.get("response") if isinstance(row.get("response"), dict) else {}
    # A tool_call agent event (the current agent's shape for an HTTP action) nests status_code
    # under "action" rather than at the row's top level.
    action = row.get("action") if isinstance(row.get("action"), dict) else {}
    code = (row.get("status_code") or attrs.get("status_code") or attrs.get("status")
            or response.get("status_code") or response.get("status") or row.get("status")
            or action.get("status_code"))
    if type(code) is not int or not 100 <= code <= 599:
        return None
    at = _date(row.get("timestamp") or row.get("at"), timestamp=True) or UNKNOWN
    return EvidenceFact(id_, at, f"기록된 HTTP 응답 상태는 {code}입니다.")


def _proof_facts(assessment: dict, sealed: dict) -> dict[str, EvidenceFact]:
    proof = assessment.get("proof_bundle")
    if not proof or not verify_proof_bundle(proof, sealed):
        return {}
    original = sealed.get("assessment")
    if not isinstance(original, dict) or any(assessment.get(key) != original.get(key) for key in ("conclusion", "findings", "evidence_refs")):
        return {}
    refs = {item["ref"] for item in proof["bindings"]}
    facts = {}
    for kind in ("agent", "browser"):
        for row in sealed.get(f"{kind}_events") or []:
            if not isinstance(row, dict) or type(row.get("seq")) is not int:
                continue
            ref = f"{kind}:{row['seq']}"
            if ref in refs and (fact := _http_fact(ref, row)):
                facts[ref] = fact
    return facts


def _evidence_for(doc: dict, agent: dict, facts: dict[str, EvidenceFact], actions: dict, *, legacy: bool) -> tuple[EvidenceFact, ...]:
    hidden = {item.get("seq") for item in doc.get("evidence") or [] if item.get("include") is False}
    refs = set(agent.get("evidence_refs") or doc.get("evidence_refs") or [])
    evidence = [fact for ref, fact in facts.items() if ref in refs and int(ref.split(":")[1]) not in hidden]
    if legacy:
        for item in doc.get("evidence") or []:
            id_ = _identifier(item.get("id"))
            action = actions.get(item.get("action_id"))
            if item.get("include") and item.get("kind") == "action" and id_ and action:
                if action.get("seq") == (doc.get("proof") or {}).get("step") and (fact := _http_fact(id_, action)):
                    evidence.append(fact)
    return tuple({item.id: item for item in evidence}.values())


def _risk(doc: dict, agent: dict) -> tuple[str, str]:
    vector = doc.get("cvss_vector") or agent.get("cvss_vector") or ""
    tags = {_normal(tag).lstrip("#") for tag in doc.get("tags") or []}
    if isinstance(vector, str) and cvss.VECTOR.fullmatch(vector):
        score = cvss.base_score(vector)
        band = {"critical": "치명", "high": "높음", "medium": "중간", "low": "낮음"}.get(cvss.severity(score), INFORMATIONAL)
        return band, f"CVSS {vector.split('/')[0].split(':')[1]} · {score:.1f}점 · {vector}"
    return (INFORMATIONAL if tags & {"정보성", "informational"} else UNRATED), "CVSS 미평가"


def _domain(doc: dict, agent: dict) -> str:
    tags = {_normal(tag).lstrip("#") for tag in doc.get("tags") or []}
    direct = next((domain for domain in DOMAINS if _normal(domain) in tags), None)
    if direct:
        return direct
    if doc.get("wstg_controls") or doc.get("owasp") or agent.get("owasp_id"):
        return DOMAINS[0]
    return DOMAINS[-1]


def _finding_title(doc: dict, agent: dict, cwe: str) -> str:
    title = safe_text(doc.get("title") or agent.get("title"))
    if _KOREAN.search(title):
        return title
    if cwe:
        return f"{CWE_TITLES.get(cwe, '취약점 발견')} ({cwe})"
    return "취약점 세부 명칭 미확인"


def _document_prose(doc: dict, key: str, fallback: str = "") -> str:
    return safe_text(doc.get(key), fallback) if key not in (doc.get("ai_drafts") or []) else fallback


def _finding(id_: str, doc: dict, agent: dict, ambiguous: bool, evidence: tuple[EvidenceFact, ...],
             assessment: dict, weakness: dict, *, legacy: bool) -> Finding:
    cwe = _cwe(doc) or _cwe(agent)
    review = weakness.get("review") or {}
    reviewed = (review.get("status") == "accepted" and weakness.get("state") == "confirmed"
                and (legacy or (bool(agent) and assessment.get("review_status") == "accepted"
                                and assessment.get("conclusion") == "finding_confirmed")))
    automatic = "ai-auto" in {review.get("reviewed_by"), assessment.get("reviewed_by")}
    if ambiguous:
        status, note = PENDING, "동일 발견 여부를 확인해야 합니다."
    elif review.get("status") == "rejected":
        # An AI review that rejected the CWE is neither "no evidence" nor "pending": say what happened and keep it open for a person.
        status, note = PENDING, "AI 자동 검토가 이 취약점 분류를 기각했습니다. 사람의 확인이 필요합니다." + (
            f" 사유: {safe_text(review.get('note'))[:200]}" if safe_text(review.get("note")) else "")
    elif not evidence:
        status, note = NO_EVIDENCE, "고객용으로 표시할 수 있는 개별 증빙을 확인하지 못했습니다."
    elif review.get("status") == "accepted" and weakness.get("state") != "confirmed":
        # Accepted by review, but the Run's own result does not stand behind it (errored, rejected, or no confirmed conclusion).
        status, note = PENDING, "AI 자동 검토는 수락했으나 Run 결과가 이 발견을 뒷받침하지 않아 확인 처리하지 않았습니다."
    elif not reviewed:
        status, note = PENDING, "취약점 확인 검토 기록을 확인하지 못했습니다."
    else:
        stamp = _date(review.get("reviewed_at"))
        # An automatic acceptance is stated as such: it is not a person's approval and not independent verification.
        label = ("AI 자동 검토 수락 (사람의 승인 및 독립 검증 아님)" if automatic else "개별 증빙 및 취약점 검토 승인 확인")
        status, note = CONFIRMED, f"{label}{f' ({stamp})' if stamp else ''}"

    risk, score = _risk(doc, agent)
    refs = [item for item in [cwe, *(doc.get("wstg_controls") or []), *(agent.get("cve_ids") or [])]
            if isinstance(item, str) and _IDENTIFIERS.fullmatch(item)]
    notes = safe_text(doc.get("retest_notes"))
    retest = doc.get("retest_status")
    if retest == "resolved":
        result, action = ("해소", "조치 완료") if notes else ("해소 근거 미확인", "재점검 대기")
    elif retest == "partial":
        result, action = "부분 해소", "조치 중"
    elif retest in {"open", "changed", "new"} and notes:
        result, action = "미해소", "조치 중"
    elif retest == "accepted":
        result, action = "미실시", "위험 수용"
    else:
        result, action = "미실시", "기록 미확인"

    observation = _document_prose(doc, "summary") or _document_prose(doc, "description")
    if not observation and agent:
        observation = "에이전트가 이 항목을 발견으로 제출했습니다. 상세 관찰 내용은 미확인입니다."
    return Finding(
        id=id_, title=_finding_title(doc, agent, cwe),
        assets=_values(doc.get("affected_components") or agent.get("affected_components")),
        state=status, state_reason=note, domain=_domain(doc, agent), risk=risk,
        rationale=_document_prose(doc, "cvss_rationale") or safe_text(agent.get("cvss_rationale"), UNKNOWN),
        references=" · ".join([*dict.fromkeys(refs), score]), observation=observation or UNKNOWN, evidence=evidence,
        impact=_document_prose(doc, "impact", UNKNOWN),
        recommendation=(_document_prose(doc, "recommendation") or safe_text(doc.get("short_recommendation"))
                        or safe_text(agent.get("recommendation"), UNKNOWN)),
        owner=safe_text(doc.get("assigned_to"), "미지정"), retest=result, retest_note=notes, action=action,
    )


def build(payload: dict, *, sealed: dict | None = None, version: int | None = None, match_sources: bool = False) -> CustomerReport:
    doc, derived = payload["doc"], payload["derived"]
    sources = payload["customer_sources"]
    run = sources["run"]
    assessment = run.get("assessment") or {}
    scope = doc.get("scope") or {}
    assets = _values(scope.get("targets") or sources.get("targets"))
    included = ", ".join(_values(sources.get("scope_include")))
    excluded = ", ".join(_values(sources.get("scope_exclude")))
    saved = payload.get("persisted") is True or version is not None
    checks = _coverage(doc, derived, run, assessment, saved=saved)
    weaknesses = {row["id"]: row for row in sources["weaknesses"]}
    facts = _proof_facts(assessment, sealed or {})
    actions = {row["action_id"]: row for row in derived.get("actions") or [] if row.get("action_id")}
    run_id = payload["run_id"]
    customer = safe_text(doc.get("customer"), UNKNOWN)
    context = [_normal(doc.get("customer")), sorted(_key_set(list(assets))), _normal(scope.get("text")), run_id]
    findings = []
    ids = set()
    doc_items = doc.get("findings") or []
    agent_items = [item for item in assessment.get("findings") or [] if isinstance(item, dict)]
    for pos, (item, agent, ambiguous) in enumerate(_merge_findings(doc_items, agent_items, saved=saved, match_sources=match_sources), 1):
        cwe = _cwe(item) or _cwe(agent)
        source_id = (_entity_id(item) if saved else "") or _entity_id(agent)
        if match_sources:
            source_id = _entity_id(agent) or source_id
        id_ = source_id
        if not id_ or id_ in ids:
            key = [context, cwe, sorted(_key_set(item.get("affected_components") or agent.get("affected_components"))),
                   sorted(_key_set(item.get("evidence_refs") or agent.get("evidence_refs"))),
                   _normal(item.get("title") or agent.get("title"))]
            digest = hashlib.sha256(json.dumps(key, ensure_ascii=False).encode()).hexdigest()[:8].upper()
            id_ = f"V-{digest}"
            if id_ in ids:
                id_ = f"{id_}-{pos}"
        ids.add(id_)
        legacy = not assessment and len(doc_items) == 1 and (item.get("proof") or {}).get("state") == "confirmed"
        evidence = _evidence_for(item, agent, facts, actions, legacy=legacy)
        finding = _finding(id_, item, agent, ambiguous, evidence, assessment, weaknesses.get(cwe, {}), legacy=legacy)
        findings.append(replace(finding, source_id=source_id, cwe=cwe))

    start = _date(scope.get("start_date")) or _date(run.get("started_at"))
    end = _date(scope.get("end_date")) or _date(run.get("finished_at") or sources.get("finished_at"))
    period = UNMEASURED if start and end and start > end else f"{start or UNKNOWN} ~ {end or UNKNOWN}"
    status = RUN_STATUS.get(run.get("status"), UNKNOWN)
    reason = TERMINATION.get(assessment.get("termination_reason") or run.get("termination_reason"), "")
    coverage_note = f"실행 상태 · {status}" + (f" ({reason})" if reason else "")
    if not checks:
        coverage_note += ". 점검 항목 기록이 없어 수행 범위를 확인할 수 없습니다."
    versions = payload.get("versions") or []
    history = [(f"v{item['version']}", _date(item.get("created_at")) or UNKNOWN,
                safe_text(item.get("description"), UNKNOWN), safe_text(item.get("created_by"), UNKNOWN))
               for item in reversed(versions) if version is None or item["version"] <= version]
    work_status = {"in_progress": "작성 중", "ready_for_review": "검토 대기", "needs_improvement": "수정 필요",
                   "finished": "콘솔 문서 확정"}.get(doc.get("status"), UNKNOWN)
    executive = _document_prose(doc, "executive_summary") if saved else ""
    notice = simulation_notice(run)
    if notice:
        executive = executive.removeprefix(notice).lstrip()
    if conclusion := ASSESSMENT.get(assessment.get("conclusion")):
        executive = "\n".join(filter(None, (f"에이전트 평가 · {conclusion}", executive)))
    agent_limits = safe_text(assessment.get("limitations"))
    if agent_limits:
        agent_limits = f"에이전트가 보고한 한계 (원문)\n{agent_limits}"
    return CustomerReport(
        customer=customer, title=safe_text(doc.get("title"), UNKNOWN),
        classification=safe_text(doc.get("classification"), UNKNOWN), period=period,
        report_date=_date(doc.get("report_date")) or end or UNKNOWN,
        scope="\n".join(filter(None, (safe_text(scope.get("objective")), safe_text(scope.get("text")),
                                      f"기록된 포함 범위 · {included}" if included else ""))) or UNKNOWN,
        exclusions="\n".join(filter(None, (safe_text(scope.get("out_of_scope")), f"기록된 제외 범위 · {excluded}" if excluded else "",
                                           agent_limits))) or UNKNOWN,
        assets=assets, environment=safe_text(run.get("environment"), UNKNOWN), checks=checks,
        coverage_note=coverage_note, executive=executive, execution_notice=notice,
        lead=safe_text((doc.get("lead") or {}).get("name"), "미지정"),
        reviewer=safe_text((doc.get("reviewer") or {}).get("name"), "미지정"),
        work_status=work_status, is_retest=doc.get("is_retest", False),
        integration=tuple((str(key), safe_text(value, UNKNOWN)) for key, value in sources.get("integration", ())),
        version=f"v{version}" if version is not None else "현재 문서", history=history, findings=findings,
    )
