import { msg } from "../../i18n/index.ts";
import type { Severity } from "../alerts/alertFeed.ts";

/**
 * An caseItem: alerts someone decided to look into together, with a status, a description and notes. The server keeps them as
 * Cases (`/api/cases`); the console says caseItem.
 */
export type CaseStatus = "open" | "investigating" | "resolved";

export type HistoryItem = {
  action: string;
  from_status: string | null;
  to_status: string | null;
  note: string | null;
  at: string;
  by: string;
  /** What the row is about as data (a count, the old and new title, an alert id); the console words it. */
  detail: { count?: number; alert_id?: string; title?: { from: string; to: string }; description?: boolean; to_case?: string; from_case?: string } | null;
};

export type Case = {
  case_id: string;
  title: string;
  description: string | null;
  severity: Severity;
  status: CaseStatus;
  created_at: string;
  created_by: string;
  updated_at: string;
  alert_ids: string[];
  /** Only on the list. */
  alert_count?: number;
  history: HistoryItem[];
};

export const CASE_STATUS_LABEL: Record<CaseStatus, string> = { open: msg("경고 메모 대기"), investigating: msg("경고 메모 진행 중"), resolved: msg("경고 메모 종료") };
export const STATUS_ORDER: CaseStatus[] = ["open", "investigating", "resolved"];

/** The one step an caseItem can take from where it is: begin, close, or open again. */
export const NEXT_STEP: Record<CaseStatus, { action: "start" | "resolve" | "reopen"; label: string }> = {
  open: { action: "start", label: msg("경고 메모 시작") },
  investigating: { action: "resolve", label: msg("경고 메모 종료") },
  resolved: { action: "reopen", label: msg("경고 메모 다시 열기") },
};

const ACTION_LABEL: Record<string, string> = {
  create: msg("경고 메모 생성"),
  add_alerts: msg("실행경고 추가"),
  remove_alerts: msg("실행경고 제외"),
  move_in: msg("실행경고 옮겨 옴"),
  move_out: msg("실행경고 옮겨 감"),
  edit: msg("수정"),
  start: msg("경고 메모 시작"),
  resolve: msg("경고 메모 종료"),
  reopen: msg("경고 메모 다시 열기"),
  note: msg("메모"),
};

/** `run#3:roe.violation` as it is shown to a person: the Run and its step, without the rule. */
export const alertName = (alertId: string) => alertId.split(":")[0] ?? alertId;

/**
 * A history row as two lines: what happened, and what it was about. `say` words a key (the console passes its translator); the keys come
 * from the data the server kept, so nothing here depends on the language the server wrote in.
 */
export function historyLine(item: HistoryItem, say: (key: string, vars?: Record<string, string | number>) => string): { title: string; text: string | null } {
  const title = say(ACTION_LABEL[item.action] ?? item.action);
  const { detail } = item;
  if (item.action === "note") return { title, text: item.note };
  if (!detail) return { title, text: item.note };
  if (detail.count != null) return { title, text: say(msg("실행경고 {n}건"), { n: detail.count }) };
  if (item.action === "edit") {
    const parts = [detail.title ? say(msg("이름: {from} → {to}"), { from: detail.title.from, to: detail.title.to }) : null, detail.description ? say(msg("설명 수정")) : null];
    return { title, text: parts.filter(Boolean).join(" · ") || null };
  }
  if (detail.alert_id) return { title, text: alertName(detail.alert_id) };
  return { title, text: item.note };
}
