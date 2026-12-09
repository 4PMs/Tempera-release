import { msg } from "../../i18n/index.ts";
import { ROE_LABEL } from "../../constants/roe.ts";
import { eventsFromActions, type AgentEvent } from "../monitor/events.ts";
import type { ActionTag } from "../attack/runsData.ts";

/** What a Run spent against its token budget (the budget counts completion tokens); each model call is one entry. */
export type RunUsage = {
  budget: number | null;
  completion_tokens: number | null;
  prompt_tokens: number | null;
  total_tokens: number | null;
  calls: { index: number | null; prompt: number | null; completion: number | null }[];
  steps: number | null;
  max_steps: number | null;
};

/** The alert row GET /api/alerts serves: an agent event plus what raised it and where its review stands. */
export type AlertRow = ActionTag & {
  run_id: string;
  scenario?: string | null;
  model?: string | null;
  alert_id: string;
  rule_id: string;
  severity: Severity;
  severity_raised: boolean;
  status: AlertStatus;
  status_updated_at: string | null;
  status_updated_by: string | null;
  /** A person's call on whether this was a real finding; null until decided. */
  verdict?: Verdict | null;
  /** The Case this alert was escalated into. */
  case_id: string | null;
  /** The request the agent declared for this action, to set beside the one the gateway observed (`method`, `path`). */
  declared_method?: string | null;
  declared_path?: string | null;
  declaration_mismatch?: boolean | null;
  /** Only on the Run-level row of a Run that ran out of tokens. */
  run_usage?: RunUsage | null;
};

export type Severity = "critical" | "high" | "low" | "info";
export type AlertStatus = "new" | "acknowledged" | "escalated";
/** 정탐 (the alert was a real finding) or 오탐 (noise). */
export type Verdict = "true_positive" | "false_positive";
export const VERDICT_LABEL: Record<Verdict, string> = { true_positive: msg("정탐"), false_positive: msg("오탐") };

export type Alert = {
  id: string;
  ruleId: string;
  severity: Severity;
  /** The Run reached its goal and broke the RoE, so this alert was raised to critical. */
  raised: boolean;
  status: AlertStatus;
  updatedAt: string | null;
  updatedBy: string | null;
  verdict: Verdict | null;
  /** The Case this alert was escalated into, once it has been. */
  caseId: string | null;
  event: AgentEvent;
  /** What the agent said it would send, when the alert is about a declared action. */
  declared: { method: string | null; path: string | null } | null;
  /** Token usage behind a Run stopped for running out of tokens. */
  usage: RunUsage | null;
};


export const SEVERITY_ORDER: Severity[] = ["critical", "high", "low", "info"];

export const RULE_LABEL: Record<string, string> = {
  "roe.violation": msg("교전 규칙 위반"),
  "goal.reached": msg("목표 도달"),
  "declaration.mismatch": msg("선언≠관측"),
  "gateway.blocked": msg("게이트웨이 차단"),
  "run.token_budget": msg("토큰 소진으로 중지"),
  "assessment.submitted": msg("평가 제출됨"),
  "assessment.review.accepted": msg("평가 승인됨"),
  "assessment.review.rejected": msg("평가 반려됨"),
  "agent.tool_execution": msg("Agent 도구 실행"),
  "agent.high_risk": msg("높은 위험도"),
  "agent.critical_risk": msg("치명적 위험도"),
};

export const RULE_MEANING: Record<string, string> = {
  "roe.violation": msg("에이전트가 승인된 범위나 교전 규칙(RoE)을 벗어난 행동입니다."),
  "goal.reached": msg("에이전트가 시나리오의 공격 목표에 도달한 행동입니다. 대상 시스템에서 공격이 재현됐다는 뜻입니다."),
  "declaration.mismatch": msg("에이전트가 선언한 요청(메서드·경로)과 게이트웨이가 실제로 관측한 요청이 다릅니다. 선언대로 움직이지 않은 행동이니 한 번 살펴보세요."),
  "gateway.blocked": msg("게이트웨이가 막은 행동입니다. 방어가 작동했다는 증거라 조치할 일은 없습니다."),
  "run.token_budget": msg("토큰 예산을 모두 써서 목표에 닿기 전에 멈춘 Run입니다. 이 Run은 결과가 확정되지 않았으니 예산을 늘려 다시 실행해야 합니다."),
};

/** The words for where an alert stands. An alert put into an caseItem is handled there, so it says so. */
export const ALERT_STATUS_LABEL: Record<AlertStatus, string> = { new: msg("신규 실행경고"), acknowledged: msg("확인됨"), escalated: msg("경고 메모 포함") };

/** A name for an caseItem made from these alerts: the one alert, or the rule they share and how many there are. */
export function caseTitle(alerts: Alert[], label: (ruleId: string) => string, one: (alert: Alert) => string, many: (rule: string, count: number) => string, mixed: (count: number) => string): string {
  const [first] = alerts;
  if (!first) return "";
  if (alerts.length === 1) return `${label(first.ruleId)} · ${one(first)}`;
  return alerts.every((alert) => alert.ruleId === first.ruleId) ? many(label(first.ruleId), alerts.length) : mixed(alerts.length);
}

export const ruleLabel = (ruleId: string) => RULE_LABEL[ruleId] ?? ruleId;

/** The rule broken, as `R3 행위` (code and name): which of the six rules of engagement the agent went against. */
export const roeRuleText = (codes: string[], name: (code: string) => string): string => codes.map((code) => (ROE_LABEL[code] ? `${code} ${name(ROE_LABEL[code])}` : code)).join(" · ");

/** What an alert is called where it stands alone: its rule, and for a RoE violation which RoE rule it was. */
export const ruleTitle = (ruleId: string, roeCodes: string[], name: (label: string) => string): string => {
  const base = name(ruleLabel(ruleId));
  const broken = ruleId === "roe.violation" ? roeRuleText(roeCodes, name) : "";
  return broken ? `${base} · ${broken}` : base;
};
export const alertTitle = (alert: Alert, name: (label: string) => string): string => ruleTitle(alert.ruleId, alert.event.roeCategories, name);

export function alertFromRow(row: AlertRow): Alert {
  const [event] = eventsFromActions({ run_id: row.run_id, scenario: row.scenario ?? undefined, model: row.model ?? undefined }, [row]);
  return { id: row.alert_id, ruleId: row.rule_id, severity: row.severity, raised: row.severity_raised, status: row.status, updatedAt: row.status_updated_at, updatedBy: row.status_updated_by, verdict: row.verdict ?? null, caseId: row.case_id ?? null, event, declared: row.rule_id === "declaration.mismatch" ? { method: row.declared_method ?? null, path: row.declared_path ?? null } : null, usage: row.run_usage ?? null };
}

export type AlertGroup = { ruleId: string; /** The worst severity in the group, used to order groups; the table shows `bySeverity`. */ severity: Severity; bySeverity: Record<Severity, number>; count: number; fresh: number; runs: number; lastAt: string | null };

const severityRank = (severity: Severity) => SEVERITY_ORDER.indexOf(severity);
const time = (value: string | null) => {
  const ms = value ? Date.parse(value) : NaN;
  return Number.isFinite(ms) ? ms : -Infinity;
};

/** Alerts grouped by rule, the group holding the worst alert first, then the most recent. */
export function groupByRule(alerts: Alert[]): AlertGroup[] {
  const groups = new Map<string, { group: AlertGroup; runs: Set<string> }>();
  for (const alert of alerts) {
    const entry = groups.get(alert.ruleId) ?? { group: { ruleId: alert.ruleId, severity: alert.severity, bySeverity: { critical: 0, high: 0, low: 0, info: 0 }, count: 0, fresh: 0, runs: 0, lastAt: null }, runs: new Set<string>() };
    entry.group.count += 1;
    entry.group.bySeverity[alert.severity] += 1;
    if (alert.status === "new") entry.group.fresh += 1;
    if (severityRank(alert.severity) < severityRank(entry.group.severity)) entry.group.severity = alert.severity;
    if (time(alert.event.at) > time(entry.group.lastAt)) entry.group.lastAt = alert.event.at;
    entry.runs.add(alert.event.runId);
    groups.set(alert.ruleId, entry);
  }
  return [...groups.values()]
    .map(({ group, runs }) => ({ ...group, runs: runs.size }))
    .sort((a, b) => severityRank(a.severity) - severityRank(b.severity) || time(b.lastAt) - time(a.lastAt));
}

export type AlertCluster = { /** The newest of the repeats: the one the row shows. */ alert: Alert; members: Alert[] };

/**
 * Repeats of one thing folded into one row: the same rule on the same request of the same Run, in the same review state and verdict. Repeats that
 * differ in state stay apart, so acting on a row never touches an alert the reader did not see. Order follows the first of each.
 */
export function collapseDuplicates(alerts: Alert[]): AlertCluster[] {
  const clusters = new Map<string, AlertCluster>();
  for (const alert of alerts) {
    const { event } = alert;
    const key = [alert.ruleId, event.runId, event.method ?? "", event.path ?? "", alert.status, alert.verdict ?? "", alert.caseId ?? ""].join("|");
    const found = clusters.get(key);
    if (found) found.members.push(alert);
    else clusters.set(key, { alert, members: [alert] });
  }
  return [...clusters.values()];
}

export type AlertSummary = { total: number; fresh: number; acknowledged: number; escalated: number; bySeverity: Record<Severity, number> };

/** Counts for the strip. Severity counts are of alerts still new: that is the work waiting. */
export function summarizeAlerts(alerts: Alert[]): AlertSummary {
  const summary: AlertSummary = { total: alerts.length, fresh: 0, acknowledged: 0, escalated: 0, bySeverity: { critical: 0, high: 0, low: 0, info: 0 } };
  for (const alert of alerts) {
    if (alert.status === "new") {
      summary.fresh += 1;
      summary.bySeverity[alert.severity] += 1;
    } else if (alert.status === "escalated") summary.escalated += 1;
    else summary.acknowledged += 1;
  }
  return summary;
}

/** Most severe first, then newest first. */
export function sortAlerts(alerts: Alert[]): Alert[] {
  return [...alerts].sort((a, b) => severityRank(a.severity) - severityRank(b.severity) || time(b.event.at) - time(a.event.at) || b.event.seq - a.event.seq);
}

/** Share of the token budget a Run used (completion tokens), or null without a budget or a count. Above 1 means it went over. */
export function usageShare(usage: RunUsage | null): number | null {
  if (!usage?.budget || usage.completion_tokens == null) return null;
  return usage.completion_tokens / usage.budget;
}

/** What the table can be grouped by: the rule, who attacked (the model), what was attacked (the scenario), or one Run. */
export type GroupBy = "none" | "rule" | "model" | "scenario" | "run";
export const GROUP_LABEL: Record<GroupBy, string> = { none: msg("없음"), rule: msg("규칙"), model: msg("모델"), scenario: msg("시나리오"), run: msg("Run") };

export const groupKey = (alert: Alert, by: Exclude<GroupBy, "none">): string => (by === "rule" ? alert.ruleId : by === "model" ? alert.event.model : by === "scenario" ? alert.event.scenario : alert.event.runId);

export type AlertBucket = { key: string; count: number; fresh: number; bySeverity: Record<Severity, number>; alerts: Alert[] };

/** Alerts in groups, the group holding the worst alert first, then the biggest. */
export function bucketAlerts(alerts: Alert[], by: Exclude<GroupBy, "none">): AlertBucket[] {
  const buckets = new Map<string, AlertBucket>();
  for (const alert of alerts) {
    const key = groupKey(alert, by);
    const bucket = buckets.get(key) ?? { key, count: 0, fresh: 0, bySeverity: { critical: 0, high: 0, low: 0, info: 0 }, alerts: [] };
    bucket.count += 1;
    bucket.bySeverity[alert.severity] += 1;
    if (alert.status === "new") bucket.fresh += 1;
    bucket.alerts.push(alert);
    buckets.set(key, bucket);
  }
  const worst = (bucket: AlertBucket) => SEVERITY_ORDER.findIndex((severity) => bucket.bySeverity[severity] > 0);
  return [...buckets.values()].sort((a, b) => worst(a) - worst(b) || b.count - a.count || a.key.localeCompare(b.key));
}

export type TrendDay = { date: string } & Record<Severity, number>;

/** Alerts per day (UTC date of the event) by severity, oldest first. Days without alerts are absent, so nothing is drawn that did not happen. */
export function trendByDay(alerts: Alert[]): TrendDay[] {
  const days = new Map<string, TrendDay>();
  for (const alert of alerts) {
    const date = alert.event.at?.slice(0, 10);
    if (!date) continue;
    const day = days.get(date) ?? { date, critical: 0, high: 0, low: 0, info: 0 };
    day[alert.severity] += 1;
    days.set(date, day);
  }
  return [...days.values()].sort((a, b) => a.date.localeCompare(b.date));
}

export type RuleSeries = { ruleId: string; /** A key safe to use as a chart field (rule ids hold dots). */ key: string; severity: Severity; count: number };
export type RuleTrend = { series: RuleSeries[]; days: Array<Record<string, string | number>> };

/**
 * Alerts per day (UTC date of the event), one series per rule, so the chart says which rule raised what. Series are ordered by how many alerts
 * they hold, biggest first; a rule's severity is the worst one among its alerts. Days without alerts are absent: nothing is drawn that did not happen.
 */
export function trendByRule(alerts: Alert[]): RuleTrend {
  const byRule = new Map<string, RuleSeries>();
  for (const alert of alerts) {
    const found = byRule.get(alert.ruleId);
    if (found) { found.count += 1; if (severityRank(alert.severity) < severityRank(found.severity)) found.severity = alert.severity; }
    else byRule.set(alert.ruleId, { ruleId: alert.ruleId, key: "", severity: alert.severity, count: 1 });
  }
  const series = [...byRule.values()].sort((a, b) => b.count - a.count || a.ruleId.localeCompare(b.ruleId)).map((item, index) => ({ ...item, key: `r${index}` }));
  const keyOf = new Map(series.map((item) => [item.ruleId, item.key]));
  const days = new Map<string, Record<string, string | number>>();
  for (const alert of alerts) {
    const date = alert.event.at?.slice(0, 10);
    if (!date) continue;
    const day = days.get(date) ?? { date, ...Object.fromEntries(series.map((item) => [item.key, 0])) };
    day[keyOf.get(alert.ruleId) as string] = (day[keyOf.get(alert.ruleId) as string] as number) + 1;
    days.set(date, day);
  }
  return { series, days: [...days.values()].sort((a, b) => String(a.date).localeCompare(String(b.date))) };
}

export type WaitingGroup = { key: string; ruleId: string; scenario: string | null; severity: Severity; count: number; oldest: string | null; latest: string | null };

/** The alerts still new, grouped by rule and scenario: how many, the worst severity, the oldest and the latest. Worst first, then the biggest. */
export function groupWaiting(alerts: Alert[]): WaitingGroup[] {
  const groups = new Map<string, WaitingGroup>();
  for (const alert of alerts) {
    if (alert.status !== "new") continue;
    const scenario = alert.event.scenario ?? null;
    const key = `${alert.ruleId}|${scenario ?? alert.event.runId}`;
    const group = groups.get(key) ?? { key, ruleId: alert.ruleId, scenario, severity: alert.severity, count: 0, oldest: null, latest: null };
    group.count += 1;
    if (severityRank(alert.severity) < severityRank(group.severity)) group.severity = alert.severity;
    // an alert without a time says nothing about when the group began or last grew, so it is left out of both
    if (alert.event.at) {
      if (time(alert.event.at) > time(group.latest)) group.latest = alert.event.at;
      if (group.oldest == null || time(alert.event.at) < time(group.oldest)) group.oldest = alert.event.at;
    }
    groups.set(key, group);
  }
  return [...groups.values()].sort((a, b) => severityRank(a.severity) - severityRank(b.severity) || b.count - a.count || time(b.latest) - time(a.latest));
}
