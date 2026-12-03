import { msg, t } from "../../i18n/index.ts";
import { APPROVAL_LABEL, CHECK_LABEL, STAGE_LABEL, windowText, type Tone, type Window } from "./envModel.ts";

/** Shapes of GET /api/audit (console/backend/audit.py). */
export type AuditChange = { field: string; group: string; before: unknown; after: unknown };
export type AuditEntry = { seq: number; at: string; actor: string; action: string; entity_type: string; entity_id: string; changes: AuditChange[]; detail: Record<string, unknown>; hash: string; prev_hash: string };
export type AuditVerdict = { ok: boolean; checked: number; broken_at: number | null; reason: "missing" | "altered" | null };

export const ACTION_LABEL: Record<string, string> = {
  "environment.register": msg("등록"), "environment.update": msg("변경"), "environment.delete": msg("삭제"), "run.start": msg("Run 시작"), "run.start_refused": msg("Run 시작 거절"), "run.pause": msg("Run 일시정지"), "run.resume": msg("Run 재개"),
};
// Red is for what a person has to look at: a start that was refused and an environment that was removed. The rest is simply what happened.
export const ACTION_TONE: Record<string, Tone> = { "environment.register": "neutral", "environment.update": "neutral", "environment.delete": "danger", "run.start": "neutral", "run.start_refused": "danger", "run.pause": "neutral", "run.resume": "neutral" };

export const FIELD_LABEL: Record<string, string> = {
  base_url: msg("주소"), tenant: msg("고객 / 테넌트"), asset_type: msg("자산 유형"), stage: msg("단계"), description: msg("설명"), tags: msg("태그"),
  excluded_hosts: msg("제외"), "scope.allowed": msg("포함"), "scope.ports": msg("허용 포트"), "scope.window": msg("시험 가능 시간"), "scope.notes": msg("메모"),
  "approval.status": msg("승인 상태"), "approval.approved_by": msg("승인자"), "approval.approved_at": msg("승인일"), "approval.valid_from": msg("유효 시작"), "approval.valid_until": msg("유효 종료"), "approval.reference": msg("근거"),
  contacts: msg("비상 연락처"),
};

export type Described = { label: string; before?: string; after?: string; added?: string[]; removed?: string[] };

const list = (value: unknown): string[] => (Array.isArray(value) ? value.map(String) : []);

/** One value as it is read in the history: a name instead of a code, a dash for nothing. */
export function formatValue(field: string, value: unknown): string {
  if (value === "" || value == null) return "—";
  if (field === "stage") return t(STAGE_LABEL[String(value) as keyof typeof STAGE_LABEL] ?? String(value));
  if (field === "approval.status") return t(APPROVAL_LABEL[String(value) as keyof typeof APPROVAL_LABEL] ?? String(value));
  if (field === "scope.window" && typeof value === "object") return windowText(value as Window) || "—";
  if (Array.isArray(value)) return value.map(String).join(", ") || "—";
  return String(value);
}

/** A change as lines to show: a list says what was added and what was taken out, anything else says from what to what. */
export function describeChange(change: AuditChange): Described {
  const label = t(FIELD_LABEL[change.field] ?? change.field);
  if (Array.isArray(change.before) || Array.isArray(change.after)) {
    const before = list(change.before);
    const after = list(change.after);
    return { label, added: after.filter((item) => !before.includes(item)), removed: before.filter((item) => !after.includes(item)) };
  }
  return { label, before: formatValue(change.field, change.before), after: formatValue(change.field, change.after) };
}

/** What a row is about, in a line: for a change, the fields; for a Run, what was started and where; for a refusal, which checks refused it. */
export function summarize(entry: AuditEntry): string {
  const detail = entry.detail;
  switch (entry.action) {
    case "environment.update":
      return entry.changes.map((change) => t(FIELD_LABEL[change.field] ?? change.field)).join(", ");
    case "environment.register":
      return [detail.stage ? t(STAGE_LABEL[String(detail.stage) as keyof typeof STAGE_LABEL] ?? String(detail.stage)) : "", String(detail.base_url ?? "")].filter(Boolean).join(" · ");
    case "environment.delete":
      return [detail.stage ? t(STAGE_LABEL[String(detail.stage) as keyof typeof STAGE_LABEL] ?? String(detail.stage)) : "", String(detail.base_url ?? ""), detail.approval ? t(APPROVAL_LABEL[String(detail.approval) as keyof typeof APPROVAL_LABEL] ?? String(detail.approval)) : ""].filter(Boolean).join(" · ");
    case "run.pause":
    case "run.resume":
      return [String(detail.scenario ?? ""), String(detail.run_id ?? "")].filter(Boolean).join(" · ");
    case "run.start":
      return [String(detail.scenario ?? ""), String(detail.model ?? ""), String(detail.target ?? "")].filter(Boolean).join(" · ");
    case "run.start_refused":
      return [String(detail.scenario ?? ""), list(detail.failed).map((id) => t(CHECK_LABEL[id] ?? id)).join(", ")].filter(Boolean).join(" · ");
    default:
      return "";
  }
}
