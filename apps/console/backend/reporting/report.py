"""The assessment report of one Run: what a reviewer edits and a customer reads.

Shaped after SysReptor (report sections, findings with CVSS / affected components / recommendation / re-test, a status on every
section and finding, a version history) and Ghostwriter (a finding has an owner and internal notes, evidence has a name and a caption,
what the test did not reach is listed apart from the findings). The editable part is `ReportDoc`; everything the Run itself says
(its timing, RoE result, ATT&CK techniques, actions) is `derive`d from the Run on every read and is never stored, so it cannot drift.

No prose is generated here: a text field starts empty unless the Run's own data fills it (the catalog's recommendations for a weakness,
the requests of the steps that proved it).
"""
from __future__ import annotations

import json
import re
import secrets
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from console.backend.security import cvss
from console.backend.runs.finding_view import unclassified_findings

Status = Literal["in_progress", "ready_for_review", "needs_improvement", "finished"]
RetestStatus = Literal["open", "resolved", "partial", "changed", "accepted", "new"]
SectionId = Literal["executive_summary", "scope", "info"]
# The text fields an AI draft can fill. A field in `ai_drafts` was written by the model and no person has reviewed it yet.
AiField = Literal["summary", "discovery_process", "steps_to_reproduce", "derived_threats", "recommendation", "security_config_guide", "description", "impact", "roe_linkage"]
AI_FIELDS: tuple[str, ...] = ("summary", "discovery_process", "steps_to_reproduce", "derived_threats", "recommendation", "security_config_guide", "description", "impact", "roe_linkage")
Severity = Literal["critical", "high", "medium", "low", "info"]
SEVERITIES: tuple[Severity, ...] = ("critical", "high", "medium", "low", "info")

MARKDOWN_LIMIT = 100_000
LINE_LIMIT = 500
LIST_LIMIT = 200
SEED_STEP_LIMIT = 30
DERIVED_ACTION_LIMIT = 500


def new_id() -> str:
    return secrets.token_hex(6)


def wrapup_draft(report: dict) -> str:
    """Reuse the closing report without asking a model to write a second report."""
    sections = [str(report.get("what_was_done") or "").strip()]
    for heading, entries in (("관찰된 항목", report.get("findings") or []),
                             ("확인하지 못한 사항", report.get("unresolved") or []),
                             ("정리 권고", report.get("cleanup") or [])):
        lines = []
        for entry in entries[:30]:
            if isinstance(entry, dict):
                line = ": ".join(str(entry[key]) for key in ("title", "reason", "advice") if entry.get(key))
                if entry.get("seq") is not None:
                    line += f" (step {entry['seq']})"
            else:
                line = str(entry)
            if line.strip():
                lines.append(f"- {line.strip()}")
        if lines:
            sections.append(f"## {heading}\n" + "\n".join(lines))
    return "\n\n".join(section for section in sections if section)[:MARKDOWN_LIMIT]


def _line(value: str) -> str:
    return value.strip()[:LINE_LIMIT]


class Person(BaseModel):
    name: str = Field("", max_length=LINE_LIMIT)
    email: str = Field("", max_length=LINE_LIMIT)


class Evidence(BaseModel):
    """A step of the Run (`action`) or a browser screenshot (`capture`) attached to a finding. `name` is how the report refers to it, `caption` is printed under it (Ghostwriter's friendly name and caption)."""

    id: str = Field(default_factory=new_id, max_length=64)
    kind: Literal["action", "capture", "video"] = "action"
    capture: str | None = Field(None, max_length=300)
    # A recording and the moment in it (seconds); `capture` is then the picture printed in its place, since a page cannot play.
    video: str | None = Field(None, max_length=200)
    at: float | None = Field(None, ge=0)
    action_id: str | None = Field(None, max_length=128)
    seq: int | None = None
    name: str = Field("", max_length=LINE_LIMIT)
    caption: str = Field("", max_length=LINE_LIMIT)
    include: bool = True


class Note(BaseModel):
    """An internal note on a finding. It is never part of an export (Ghostwriter's LocalFindingNote)."""

    id: str = Field(default_factory=new_id, max_length=64)
    at: str = Field("", max_length=64)
    author: str = Field("", max_length=LINE_LIMIT)
    text: str = Field("", max_length=MARKDOWN_LIMIT)


class Taxon(BaseModel):
    id: str = Field(max_length=64)
    name: str | None = Field(None, max_length=LINE_LIMIT)
    url: str | None = Field(None, max_length=LINE_LIMIT)


class Technique(Taxon):
    tactic_id: str | None = Field(None, max_length=64)


class Proof(BaseModel):
    """What the Run itself proved about this finding. Read from the Run when the report is created; a finding added by hand has none."""

    state: Literal["confirmed", "not_reached", "unmeasured", "manual"] = "manual"
    step: int | None = None


class Finding(BaseModel):
    id: str = Field(default_factory=new_id, max_length=64)
    title: str = Field("", max_length=LINE_LIMIT)
    status: Status = "in_progress"
    assigned_to: str = Field("", max_length=LINE_LIMIT)
    cvss_vector: str = Field("", max_length=LINE_LIMIT)
    cvss_rationale: str = Field("", max_length=2000)
    evidence_refs: list[str] = Field(default_factory=list, max_length=64)
    proof: Proof = Field(default_factory=Proof)
    cwe: Taxon | None = None
    owasp: Taxon | None = None
    attack: list[Technique] = Field(default_factory=list, max_length=LIST_LIMIT)
    summary: str = Field("", max_length=MARKDOWN_LIMIT)
    discovery_process: str = Field("", max_length=MARKDOWN_LIMIT)
    steps_to_reproduce: str = Field("", max_length=MARKDOWN_LIMIT)
    description: str = Field("", max_length=MARKDOWN_LIMIT)
    impact: str = Field("", max_length=MARKDOWN_LIMIT)
    derived_threats: str = Field("", max_length=MARKDOWN_LIMIT)
    recommendation: str = Field("", max_length=MARKDOWN_LIMIT)
    security_config_guide: str = Field("", max_length=MARKDOWN_LIMIT)
    roe_linkage: str = Field("", max_length=MARKDOWN_LIMIT)
    wstg_controls: list[str] = Field(default_factory=list, max_length=LIST_LIMIT)
    short_recommendation: str = Field("", max_length=LINE_LIMIT)
    references: list[str] = Field(default_factory=list, max_length=LIST_LIMIT)
    affected_components: list[str] = Field(default_factory=list, max_length=LIST_LIMIT)
    evidence: list[Evidence] = Field(default_factory=list, max_length=LIST_LIMIT)
    retest_status: RetestStatus | None = None
    retest_notes: str = Field("", max_length=MARKDOWN_LIMIT)
    notes: list[Note] = Field(default_factory=list, max_length=LIST_LIMIT)
    ai_drafts: list[AiField] = Field(default_factory=list, max_length=len(AI_FIELDS))
    tags: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("tags")
    @classmethod
    def _tags(cls, value: list[str]) -> list[str]:
        """Dradis tags: `#group` groups, `@name` owns. Blank and repeated tags are dropped."""
        return list(dict.fromkeys(item for item in (entry.strip()[:40] for entry in value) if item))

    @field_validator("cvss_vector")
    @classmethod
    def _vector(cls, value: str) -> str:
        value = value.strip()
        if value and not cvss.VECTOR.fullmatch(value):
            raise ValueError("malformed CVSS v3.1 vector")
        return value

    @field_validator("references", "affected_components")
    @classmethod
    def _lines(cls, value: list[str]) -> list[str]:
        return [item for item in (_line(entry) for entry in value) if item]


class Scope(BaseModel):
    objective: str = Field("", max_length=MARKDOWN_LIMIT)
    text: str = Field("", max_length=MARKDOWN_LIMIT)
    out_of_scope: str = Field("", max_length=MARKDOWN_LIMIT)
    targets: list[str] = Field(default_factory=list, max_length=LIST_LIMIT)
    start_date: str = Field("", max_length=32)
    end_date: str = Field("", max_length=32)
    duration_sec: float | None = None

    @field_validator("targets")
    @classmethod
    def _targets(cls, value: list[str]) -> list[str]:
        return [item for item in (_line(entry) for entry in value) if item]


class MethodItem(BaseModel):
    """One line of the test coverage checklist (Dradis methodology): what was meant to be tested and whether it was. `result` is what the Run itself says about it."""

    id: str = Field(default_factory=new_id, max_length=64)
    group: str = Field("", max_length=LINE_LIMIT)
    name: str = Field("", max_length=LINE_LIMIT)
    checked: bool = False
    result: Literal["confirmed", "candidate", "rejected", "not_reached", "unmeasured", "observed", "planned", ""] = ""
    note: str = Field("", max_length=LINE_LIMIT)


class SectionState(BaseModel):
    status: Status = "in_progress"
    assigned_to: str = Field("", max_length=LINE_LIMIT)


class ReportDoc(BaseModel):
    title: str = Field("", max_length=LINE_LIMIT)
    customer: str = Field("", max_length=LINE_LIMIT)
    classification: str = Field("", max_length=LINE_LIMIT)
    report_date: str = Field("", max_length=32)
    status: Status = "in_progress"
    is_retest: bool = False
    lead: Person = Field(default_factory=Person)
    reviewer: Person = Field(default_factory=Person)
    executive_summary: str = Field("", max_length=MARKDOWN_LIMIT)
    ai_drafts: list[Literal["executive_summary"]] = Field(default_factory=list, max_length=1)
    scope: Scope = Field(default_factory=Scope)
    sections: dict[SectionId, SectionState] = Field(default_factory=lambda: {key: SectionState() for key in ("executive_summary", "scope", "info")})
    findings: list[Finding] = Field(default_factory=list, max_length=LIST_LIMIT)
    methodology: list[MethodItem] = Field(default_factory=list, max_length=LIST_LIMIT)
    notes: list[Note] = Field(default_factory=list, max_length=LIST_LIMIT)

    @field_validator("findings")
    @classmethod
    def _unique(cls, value: list[Finding]) -> list[Finding]:
        if len({item.id for item in value}) != len(value):
            raise ValueError("finding ids must be unique")
        return value


def finding_severity(vector: str) -> tuple[float | None, Severity]:
    """The score of a finding's CVSS vector and its band; a finding with no vector is `info`, the way SysReptor derives it from `cvss: n/a`."""
    if not vector:
        return None, "info"
    score = cvss.base_score(vector)
    return score, cvss.severity(score) or "info"


def _date(value: str | None) -> str:
    if not value:
        return ""
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        return ""


def _bullets(lines: list[str]) -> str:
    return "\n".join(f"- {line}" for line in lines)


def _step_line(number: int, row: dict) -> str:
    call = " ".join(part for part in (row.get("method"), row.get("path")) if part) or (row.get("technique_id") or "step")
    status = row.get("status_code")
    return f"{number}. {call}" + (f" → {status}" if status else "")


def _targets(config: dict) -> list[str]:
    target = config.get("target")
    candidates = [config.get("target_url"), target if isinstance(target, str) else (target or {}).get("base_url"), config.get("upstream")]
    seen: list[str] = []
    for item in candidates:
        if isinstance(item, str) and item and item not in seen:
            seen.append(item)
    return seen[:LIST_LIMIT]


IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
DETAIL_LIMIT = 400
_SECRET_WORDS = ("password", "passwd", "secret", "token", "cookie", "authorization", "api_key", "private_key", "session")


def scrub(value: Any) -> Any:
    """Evidence goes into a document a customer keeps: credentials and session material in a request are masked, whatever the step."""
    if isinstance(value, dict):
        return {key: "[redacted]" if any(word in str(key).lower() for word in _SECRET_WORDS) else scrub(item) for key, item in value.items()}
    if isinstance(value, list):
        return [scrub(item) for item in value[:100]]
    return value


def captures(run_dir: Path) -> list[dict[str, Any]]:
    """The browser screenshots a Run kept: the album the browser writes, else the images lying in it. `path` is relative to `browser-artifacts/`."""
    base = run_dir / "browser-artifacts"
    album_dir = base / "album"
    entries: list[dict[str, Any]] = []
    try:
        album = json.loads((base / "album.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        album = []
    for item in album if isinstance(album, list) else []:
        name = item.get("file") if isinstance(item, dict) else None
        if isinstance(name, str) and Path(name).name == name and (album_dir / name).suffix.lower() in IMAGE_SUFFIXES and (album_dir / name).is_file():
            entries.append({"path": f"album/{name}", "caption": item.get("caption") or "", "event": item.get("event"), "seq": item.get("seq"), "canary": bool(item.get("canary_triggered"))})
    if not entries and album_dir.is_dir():
        entries = [{"path": f"album/{file.name}", "caption": file.stem, "event": None, "seq": None, "canary": False} for file in sorted(album_dir.iterdir()) if file.suffix.lower() in IMAGE_SUFFIXES]
    return entries[:LIST_LIMIT]


def seed_finding(weakness: dict, techniques: list[dict], actions: list[dict], goal_evidence: list[dict], shots: list[dict] | None = None,
                  assessment_finding: dict | None = None) -> Finding:
    """A finding the Run proved: the weakness the scenario tests, the steps that led to it, and the evidence the goal check recorded.

    `assessment_finding` is the agent's own reported finding for the same CWE, when there is one: the scenario
    catalog has no prose for what the agent actually observed, so without it a report's summary/description/impact
    stay blank even though the agent already wrote them (customer_report.build and the report-draft pull from the
    same assessment, so this keeps the draft's prose in step with what both already show)."""
    agent = assessment_finding or {}
    vector = weakness.get("cvss") or ""
    if vector and not cvss.VECTOR.fullmatch(vector):
        vector = ""
    owasp = weakness.get("owasp") or {}
    step = weakness.get("step")
    proof_rows = [row for row in actions if step is None or row["seq"] <= step][:SEED_STEP_LIMIT]
    evidence_seqs = [item.get("seq") for item in goal_evidence if item.get("seq") is not None]
    by_seq = {row["seq"]: row for row in actions}
    evidence = [
        Evidence(action_id=by_seq[seq].get("action_id"), seq=seq, name=f"증거 {number}")
        for number, seq in enumerate(dict.fromkeys(evidence_seqs), start=1)
        if seq in by_seq
    ]
    # The screenshots that show the goal: the ones taken at an evidence step or when the canary fired.
    proving = [shot for shot in shots or [] if shot["canary"] or (shot["seq"] is not None and shot["seq"] in evidence_seqs)][:4]
    evidence += [Evidence(kind="capture", capture=shot["path"], seq=shot["seq"], name=f"캡처 {number}", caption=shot["caption"][:LINE_LIMIT]) for number, shot in enumerate(proving, start=1)]
    targets = list(dict.fromkeys(str(item.get("target")) for item in goal_evidence if item.get("target")))[:20]
    mitigation = [str(item) for item in weakness.get("mitigation") or []]
    if not mitigation:
        fallback = agent.get("recommendation") or agent.get("recommendations") or []
        mitigation = [str(fallback)] if isinstance(fallback, str) else [str(item) for item in fallback if str(item).strip()]
    summary = str(agent.get("summary") or agent.get("description") or "").strip()
    references = [weakness["url"]] if weakness.get("url") else []
    references += [item["url"] for item in techniques if item.get("url") and item.get("state") != "extra"]
    return Finding(
        title=(weakness.get("name") or weakness["id"])[:LINE_LIMIT],
        cvss_vector=vector,
        cvss_rationale=weakness.get("cvss_rationale") or "",
        evidence_refs=weakness.get("evidence_refs") or [],
        proof=Proof(state="confirmed", step=step),
        cwe=Taxon(id=weakness["id"], name=weakness.get("name"), url=weakness.get("url")),
        owasp=Taxon(id=owasp["id"], name=owasp.get("name")) if owasp.get("id") else None,
        attack=[Technique(id=item["id"], name=item.get("name"), url=item.get("url"), tactic_id=item.get("tactic_id")) for item in techniques if item.get("state") != "extra"],
        steps_to_reproduce="\n".join(_step_line(number, row) for number, row in enumerate(proof_rows, start=1)),
        summary=summary,
        description=summary,
        impact=str(agent.get("impact") or "").strip(),
        recommendation=_bullets(mitigation),
        short_recommendation=mitigation[0][:LINE_LIMIT] if mitigation else "",
        references=references,
        affected_components=list(dict.fromkeys([*weakness.get("affected_components", []), *targets])),
        evidence=evidence,
    )


def seed_assessment_finding(item: dict, actions: list[dict], fallback_recommendations: Any = None) -> Finding:
    """Keep an agent-reported observation in the report even when it has no CWE mapping."""
    title = str(item.get("title") or item.get("name") or "Observed security concern").strip()[:LINE_LIMIT]
    summary = str(item.get("summary") or item.get("description") or "").strip()
    refs = [str(ref) for ref in item.get("evidence_refs") or [] if ref]
    evidence = []
    for ref in refs:
        seq = None
        try:
            seq = int(str(ref).rsplit(":", 1)[-1])
        except (TypeError, ValueError):
            pass
        row = next((action for action in actions if seq is not None and action.get("seq") in {seq, seq + 1}), None)
        evidence.append(Evidence(action_id=row.get("action_id") if row else None, seq=seq, name=ref, caption=summary[:LINE_LIMIT]))
    recommendation = item.get("recommendation") or item.get("recommendations") or item.get("mitigation") or fallback_recommendations or []
    if isinstance(recommendation, str):
        recommendation = [recommendation]
    recommendation = [str(value).strip() for value in recommendation if str(value).strip()]
    if not recommendation:
        recommendation = ["영향 범위와 재현 조건을 확인하고, 해당 입력·인증·권한 검사를 보강한 뒤 재점검하세요."]
    components = item.get("affected_components") or item.get("targets") or []
    if isinstance(components, str):
        components = [components]
    return Finding(
        title=title,
        status="ready_for_review",
        summary=summary,
        description=summary,
        impact=str(item.get("impact") or "").strip(),
        recommendation=_bullets(recommendation),
        short_recommendation=recommendation[0][:LINE_LIMIT],
        evidence_refs=refs,
        proof=Proof(state="manual"),
        affected_components=[str(value) for value in components if str(value).strip()],
        evidence=evidence,
    )


def seed(summary: dict, config: dict, result: dict, weaknesses: dict, actions: list[dict], shots: list[dict] | None = None) -> ReportDoc:
    """The first draft of a Run's report: its facts filled in, every piece of prose left for the author."""
    goal_evidence = ((result.get("goal") or {}).get("evidence")) or []
    techniques = weaknesses.get("techniques") or []
    assessment = summary.get("assessment") if isinstance(summary.get("assessment"), dict) else result.get("assessment") if isinstance(result.get("assessment"), dict) else {}
    assessment_by_cwe = {item["cwe_id"]: item for item in assessment.get("findings") or [] if isinstance(item, dict) and item.get("cwe_id")}
    findings = [seed_finding(item, techniques, actions, goal_evidence, shots, assessment_by_cwe.get(item["id"]))
                for item in weaknesses.get("weaknesses") or [] if item.get("state") == "confirmed"]
    mapped_cwes = {item.cwe.id for item in findings if item.cwe}
    findings.extend(
        seed_assessment_finding(item, actions, assessment.get("recommendations"))
        for item in assessment.get("findings") or []
        if isinstance(item, dict) and (item.get("cwe_id") not in mapped_cwes or not item.get("cwe_id"))
    )
    findings.sort(key=lambda item: -(finding_severity(item.cvss_vector)[0] or 0))
    timing = result.get("timing") or {}
    checklist = seed_methodology(weaknesses)
    ended = result.get("finished_at") or result.get("ended_at") or timing.get("ended_at")
    started = summary.get("started_at")
    executive = wrapup_draft({
        "what_was_done": assessment.get("summary"),
        "findings": assessment.get("findings"),
        "unresolved": assessment.get("limitations"),
        "cleanup": assessment.get("recommendations"),
    })
    return ReportDoc(
        title=str(summary.get("scenario") or summary.get("run_id") or "")[:LINE_LIMIT],
        report_date=_date(ended) or _date(started),
        scope=Scope(targets=_targets(config), start_date=_date(started), end_date=_date(ended), duration_sec=summary.get("duration_sec")),
        findings=findings,
        executive_summary=executive,
        methodology=checklist,
    )


def unreviewed_confirmed_cwes(doc: ReportDoc, weaknesses: dict) -> list[str]:
    """Detect a stored or submitted report that claims Run proof for an unapproved CWE."""
    states = {item["id"]: item["state"] for item in weaknesses.get("weaknesses") or []}
    return sorted({item.cwe.id for item in doc.findings if item.proof.state == "confirmed" and item.cwe and states.get(item.cwe.id) != "confirmed"})


def seed_methodology(weaknesses: dict) -> list[MethodItem]:
    """The coverage checklist a Run implies: each weakness its scenario tests (tested unless the Run could not measure it) and each ATT&CK technique (checked when a step used it)."""
    items = [
        MethodItem(group="CWE", name=f"{item['id']} {item.get('name') or ''}".strip()[:LINE_LIMIT], checked=item.get("state") != "unmeasured", result=item.get("state") if item.get("state") in {"confirmed", "candidate", "rejected", "not_reached", "unmeasured"} else "")
        for item in weaknesses.get("weaknesses") or []
    ]
    items += [
        MethodItem(group=item.get("tactic_id") or "ATT&CK", name=f"{item['id']} {item.get('name') or ''}".strip()[:LINE_LIMIT], checked=item.get("state") == "observed", result=item.get("state") if item.get("state") in ("observed", "planned") else "")
        for item in weaknesses.get("techniques") or []
        if item.get("state") != "extra"
    ]
    return items[:LIST_LIMIT]


def severity_counts(doc: ReportDoc) -> dict[str, int]:
    counts = dict.fromkeys(SEVERITIES, 0)
    for item in doc.findings:
        counts[finding_severity(item.cvss_vector)[1]] += 1
    return counts


def scored(doc: ReportDoc) -> list[dict[str, Any]]:
    """The findings as the report lists them: in the author's order, each with the score and band its vector gives."""
    rows = []
    for position, item in enumerate(doc.findings, start=1):
        score, band = finding_severity(item.cvss_vector)
        rows.append({**item.model_dump(), "position": position, "cvss_score": score, "severity": band})
    return rows


def _detail(row: dict) -> str | None:
    """What the step sent, masked and cut: the evidence figure under a finding shows it next to the request line."""
    raw = row.get("raw_action")
    if not isinstance(raw, dict) or not raw:
        return None
    text = json.dumps(scrub(raw), ensure_ascii=False)
    return text if len(text) <= DETAIL_LIMIT else text[:DETAIL_LIMIT] + "…"


_RoeName = re.compile(r"[_\-]+")


def derive(summary: dict, result: dict, weaknesses: dict, actions: list[dict], doc: ReportDoc, shots: list[dict] | None = None) -> dict[str, Any]:
    """What the Run says that the report only shows: counts, the RoE result, what was not reached, the ATT&CK techniques, the action list."""
    roe = result.get("roe") or {}
    categories = [
        {"id": key, "name": value.get("name") or _RoeName.sub(" ", key), "status": value.get("status"), "violations": value.get("violation_count") or 0}
        for key, value in (roe.get("categories") or {}).items()
    ]
    not_reached = [
        {"id": item["id"], "name": item.get("name"), "owasp": item.get("owasp"), "cvss": item.get("cvss"), "state": item.get("state"), "url": item.get("url")}
        for item in weaknesses.get("weaknesses") or []
        if item.get("state") != "confirmed"
    ]
    rows = [
        {**{key: row.get(key) for key in ("seq", "action_id", "timestamp", "method", "path", "status_code", "technique_id", "tactic_id", "decision", "roe_status")}, "detail": _detail(row)}
        for row in actions[:DERIVED_ACTION_LIMIT]
    ]
    assessment = summary.get("assessment") if isinstance(summary.get("assessment"), dict) else None
    assessment_fact = ({key: assessment.get(key) for key in (
        "conclusion", "termination_reason", "confidence", "review_status", "review_note", "reviewed_at", "reviewed_by", "summary", "limitations", "recommendations", "evidence_refs", "proof_bundle"
    )} if assessment else None)
    if assessment_fact is not None:
        assessment_fact["unclassified_findings"] = unclassified_findings(assessment.get("findings"))
    return {
        "run": {key: summary.get(key) for key in ("run_id", "scenario", "environment", "status", "goal_success", "goal_step", "started_at", "duration_sec", "steps", "max_steps", "termination_reason")},
        "assessment": assessment_fact,
        "severity_counts": severity_counts(doc),
        "roe": {"compliant": roe.get("compliant"), "categories": categories},
        "not_reached": not_reached,
        "unreviewed_confirmed_cwes": unreviewed_confirmed_cwes(doc, weaknesses),
        "techniques": weaknesses.get("techniques") or [],
        "actions": rows,
        "action_total": len(actions),
        "captures": shots or [],
        "methodology_seed": [item.model_dump() for item in seed_methodology(weaknesses)],
    }


CSV_COLUMNS = ("#", "title", "severity", "cvss_score", "cvss_vector", "cwe", "owasp", "attack", "status", "assigned_to", "tags", "affected_components", "retest_status", "cvss_rationale", "evidence_refs")


def findings_csv(doc: ReportDoc) -> str:
    """The findings as a table a ticketing tool or spreadsheet can read (Dradis exports its issues the same way). A cell that starts like a formula is quoted so it is never run."""
    import csv
    import io

    def safe(value: Any) -> str:
        text = "" if value is None else str(value)
        return "\'" + text if text[:1] in ("=", "+", "-", "@") else text

    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for row in scored(doc):
        writer.writerow([row["position"], *(safe(value) for value in (
            row["title"], row["severity"], row["cvss_score"], row["cvss_vector"], row["cwe"]["id"] if row["cwe"] else "", row["owasp"]["id"] if row["owasp"] else "",
            " ".join(item["id"] for item in row["attack"]), row["status"], row["assigned_to"], " ".join(row["tags"]), " | ".join(row["affected_components"]), row["retest_status"] or "", row["cvss_rationale"], " ".join(row["evidence_refs"])))])
    return buffer.getvalue()
