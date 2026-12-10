import { msg } from "@/i18n";
import type { Tone } from "../ui/badge";

/** Shapes of GET/PUT /api/runs/{id}/report (console/backend/report.py). */
export type Status = "in_progress" | "ready_for_review" | "needs_improvement" | "finished";
export type RetestStatus = "open" | "resolved" | "partial" | "changed" | "accepted" | "new";
export type Severity = "critical" | "high" | "medium" | "low" | "info";
export type SectionId = "executive_summary" | "scope" | "info";

export const STATUSES: Status[] = ["in_progress", "ready_for_review", "needs_improvement", "finished"];
export const STATUS_LABEL: Record<Status, string> = { in_progress: msg("작성 중"), ready_for_review: msg("검토 대기"), needs_improvement: msg("수정 필요"), finished: msg("확정") };
// Severity owns red, orange, blue and grey in this console (see overview/bandStyle.ts), so a review state borrows none of them: grey while it is being
// written, purple (the console's categorical colour, told apart by its label) while it waits on someone, green when it is done. Red stays for what needs
// action and is never set against green here.
export const STATUS_TONE: Record<Status, Tone> = { in_progress: "neutral", ready_for_review: "purple", needs_improvement: "purple", finished: "success" };

export const RETEST_STATUSES: RetestStatus[] = ["open", "resolved", "partial", "changed", "accepted", "new"];
export const RETEST_LABEL: Record<RetestStatus, string> = { open: msg("미해결"), resolved: msg("해결됨"), partial: msg("일부 해결"), changed: msg("변경됨"), accepted: msg("위험 수용"), new: msg("신규") };

export const SEVERITIES: Severity[] = ["critical", "high", "medium", "low", "info"];
export const SEVERITY_LABEL: Record<Severity, string> = { critical: msg("치명적"), high: msg("높음"), medium: msg("중간"), low: msg("낮음"), info: msg("정보") };
// The same scale as the CVSS bands everywhere else: the rank decides the colour (critical red, high orange, medium blue, then grey).
export const SEVERITY_TONE: Record<Severity, Tone> = { critical: "danger", high: "warning", medium: "info", low: "neutral", info: "neutral" };

export const SECTION_LABEL: Record<SectionId, string> = { executive_summary: msg("요약"), scope: msg("범위"), info: msg("기본 정보") };
export const SECTION_IDS: SectionId[] = ["executive_summary", "scope", "info"];

export type Taxon = { id: string; name?: string | null; url?: string | null };
export type Technique = Taxon & { tactic_id?: string | null };
export type Proof = { state: "confirmed" | "not_reached" | "unmeasured" | "manual"; step?: number | null };
export type Evidence = { id: string; kind: "action" | "capture" | "video"; video?: string | null; at?: number | null; capture?: string | null; action_id?: string | null; seq?: number | null; name: string; caption: string; include: boolean };
export type AiField = "summary" | "discovery_process" | "steps_to_reproduce" | "derived_threats" | "recommendation" | "security_config_guide" | "description" | "impact" | "roe_linkage";
export const AI_FIELDS: AiField[] = ["summary", "discovery_process", "steps_to_reproduce", "derived_threats", "recommendation", "security_config_guide", "description", "impact", "roe_linkage"];
export type CatalogCwe = { id: string; name: string; cvss: string | null; owasp: { id: string; name?: string } | null; mitigation?: string[]; url: string };
export type CatalogAttack = { id: string; name: string; tactic_id?: string; url: string };
export type Catalog = { cwe: CatalogCwe[]; attack: CatalogAttack[] };
export type Note = { id: string; at: string; author: string; text: string };

export type ReportFinding = {
  id: string; title: string; status: Status; assigned_to: string; cvss_vector: string; cvss_rationale?: string; evidence_refs?: string[]; proof: Proof;
  cwe: Taxon | null; owasp: Taxon | null; attack: Technique[];
  summary: string; discovery_process: string; steps_to_reproduce: string; description: string; impact: string;
  derived_threats: string; recommendation: string; security_config_guide: string; roe_linkage: string;
  wstg_controls: string[];
  short_recommendation: string;
  references: string[]; affected_components: string[]; evidence: Evidence[];
  retest_status: RetestStatus | null; retest_notes: string; notes: Note[]; ai_drafts: AiField[]; tags: string[];
};
export type ScoredFinding = ReportFinding & { position: number; cvss_score: number | null; severity: Severity };

export type MethodItem = { id: string; group: string; name: string; checked: boolean; result: "confirmed" | "candidate" | "rejected" | "not_reached" | "unmeasured" | "observed" | "planned" | ""; note: string };
export type LibraryItem = { library_id: string; title: string; source_run?: string | null; created_at: string; created_by: string; finding: ReportFinding };
export type Person = { name: string; email: string };
export type Scope = { objective: string; text: string; out_of_scope: string; targets: string[]; start_date: string; end_date: string; duration_sec: number | null };
export type SectionState = { status: Status; assigned_to: string };

export type ReportDoc = {
  title: string; customer: string; classification: string; report_date: string; status: Status; is_retest: boolean; ai_drafts: "executive_summary"[];
  lead: Person; reviewer: Person; executive_summary: string; scope: Scope;
  sections: Record<SectionId, SectionState>; findings: ReportFinding[]; methodology: MethodItem[]; notes: Note[];
};

export type DerivedAction = { detail: string | null; seq: number; action_id: string | null; timestamp: string | null; method: string | null; path: string | null; status_code: number | null; technique_id: string | null; tactic_id: string | null; decision: string | null; roe_status: string | null };
export type Capture = { path: string; caption: string; event?: string | null; seq?: number | null; canary: boolean };
export type Derived = {
  run: { run_id: string; scenario?: string | null; environment?: string | null; status?: string | null; goal_success?: boolean | null; goal_step?: number | null; started_at?: string | null; duration_sec?: number | null; steps?: number | null; max_steps?: number | null; termination_reason?: string | null };
  assessment?: { conclusion?: string | null; termination_reason?: string | null; confidence?: string | null; review_status?: string | null; review_note?: string | null; reviewed_at?: string | null; reviewed_by?: string | null; summary?: string | null; limitations?: string | string[] | null; recommendations?: string | string[] | null; evidence_refs?: string[] | null; proof_bundle?: { schema?: string; sha256?: string; complete?: boolean; bindings?: { ref: string; status: "resolved" | "unresolved"; sha256?: string }[] } | null } | null;
  severity_counts: Record<Severity, number>;
  roe: { compliant: boolean | null; categories: { id: string; name: string; status?: string | null; violations: number }[] };
  not_reached: { id: string; name?: string | null; owasp?: { id: string; name?: string } | null; cvss?: string | null; state: string; url?: string | null }[];
  unreviewed_confirmed_cwes: string[];
  techniques: { id: string; name?: string | null; tactic_id?: string | null; url?: string | null; state: string; steps: number[] }[];
  actions: DerivedAction[];
  action_total: number;
  captures: Capture[];
  methodology_seed: MethodItem[];
};
export type VersionInfo = { version: number; description: string; created_at: string; created_by: string };
export type ReportPayload = {
  run_id: string; persisted: boolean; revision: number; updated_at: string | null; updated_by: string | null;
  doc: ReportDoc; findings: ScoredFinding[]; derived: Derived; versions: VersionInfo[];
  version?: VersionInfo;
};

export const newId = () => Array.from(crypto.getRandomValues(new Uint8Array(6)), (byte) => byte.toString(16).padStart(2, "0")).join("");

export const blankFinding = (): ReportFinding => ({
  id: newId(), title: "", status: "in_progress", assigned_to: "", cvss_vector: "", proof: { state: "manual", step: null }, cwe: null, owasp: null, attack: [],
  summary: "", discovery_process: "", steps_to_reproduce: "", description: "", impact: "",
  derived_threats: "", recommendation: "", security_config_guide: "", roe_linkage: "",
  wstg_controls: [],
  short_recommendation: "",
  references: [], affected_components: [], evidence: [], retest_status: null, retest_notes: "", notes: [], ai_drafts: [], tags: [],
});

/** The fields a finding needs before the report can go out (SysReptor marks the same ones required). Each is the label of an empty field. */
export function missingFields(finding: ReportFinding): string[] {
  const empty: string[] = [];
  if (!finding.title.trim()) empty.push(msg("제목"));
  if (!finding.cvss_vector) empty.push("CVSS");
  if (!finding.summary.trim()) empty.push(msg("취약점 개요"));
  if (!finding.affected_components.length) empty.push(msg("영향받는 구성요소"));
  if (!finding.description.trim()) empty.push(msg("기술 설명"));
  if (!finding.impact.trim()) empty.push(msg("영향"));
  if (!finding.recommendation.trim()) empty.push(msg("대응 방안"));
  return empty;
}

export function missingSection(doc: ReportDoc, id: SectionId): string[] {
  if (id === "executive_summary") return doc.executive_summary.trim() ? [] : [msg("요약")];
  if (id === "scope") return [doc.scope.text.trim() ? "" : msg("범위"), doc.scope.start_date ? "" : msg("시작일"), doc.scope.end_date ? "" : msg("종료일")].filter(Boolean);
  return [doc.title.trim() ? "" : msg("제목"), doc.customer.trim() ? "" : msg("고객"), doc.lead.name.trim() ? "" : msg("책임 작성자")].filter(Boolean);
}
