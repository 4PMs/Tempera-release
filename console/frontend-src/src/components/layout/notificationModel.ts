import type { Alert, Severity } from "../alerts/alertFeed.ts";

/**
 * What the header bell shows, and above all what it leaves out. The rules follow how a SIEM keeps an analyst from drowning (notable
 * event grouping and suppression, Elastic alert grouping, Security Onion's severity-first queue):
 *  - only alerts nobody has handled count (status "new"); acknowledged ones and ones put in a Case are the Alerts page's business;
 *  - alerts of one rule in one Run are ONE notification with a count, not one per action;
 *  - below the chosen severity, or from a muted rule, nothing is shown at all (the Alerts page still lists them);
 *  - a notification you have read stays quiet until it grows: more alerts in the same group make it unread again;
 *  - a pop-up is only for a critical group that appeared after the console was opened, and only one pop-up at a time.
 */
export type Level = "critical" | "high" | "all";
/** `hours` is how far back an alert still counts (a SIEM time window): what is older is on the Alerts page, not in the bell. */
export type BellPrefs = { level: Level; muted: string[]; hours: number };
export const HOURS = [24, 168, 720] as const;
export const DEFAULT_PREFS: BellPrefs = { level: "high", muted: [], hours: 24 };

export type Notification = {
  key: string;
  ruleId: string;
  /** The RoE rules a RoE violation broke (`R3`): a group holds one set, so `R1` and `R3` are never one line. */
  roeCodes: string[];
  runId: string;
  scenario: string;
  severity: Severity;
  count: number;
  lastAt: string | null;
  alertIds: string[];
};

const RANK: Record<Severity, number> = { critical: 0, high: 1, low: 2, info: 3 };
/** The least severe rank each level still shows. */
const LEVEL_RANK: Record<Level, number> = { critical: 0, high: 1, all: 3 };

const time = (value: string | null) => {
  const ms = value ? Date.parse(value) : NaN;
  return Number.isFinite(ms) ? ms : -Infinity;
};

export function buildNotifications(alerts: Alert[], prefs: BellPrefs): Notification[] {
  const limit = LEVEL_RANK[prefs.level];
  const groups = new Map<string, Notification>();
  for (const alert of alerts) {
    if (alert.status !== "new" || RANK[alert.severity] > limit || prefs.muted.includes(alert.ruleId)) continue;
    const roeCodes = alert.ruleId === "roe.violation" ? [...(alert.event.roeCategories ?? [])].sort() : [];
    const key = [alert.ruleId, alert.event.runId, ...roeCodes].join("|");
    const group = groups.get(key) ?? { key, ruleId: alert.ruleId, roeCodes, runId: alert.event.runId, scenario: alert.event.scenario, severity: alert.severity, count: 0, lastAt: null, alertIds: [] };
    group.count += 1;
    group.alertIds.push(alert.id);
    if (RANK[alert.severity] < RANK[group.severity]) group.severity = alert.severity;
    if (time(alert.event.at) > time(group.lastAt)) group.lastAt = alert.event.at;
    groups.set(key, group);
  }
  return [...groups.values()].sort((a, b) => RANK[a.severity] - RANK[b.severity] || time(b.lastAt) - time(a.lastAt));
}

/** `seen` holds how many alerts each group had when it was last read; a group is unread while it has more than that. */
export const isUnread = (item: Notification, seen: Record<string, number>) => item.count > (seen[item.key] ?? 0);
export const unreadOf = (items: Notification[], seen: Record<string, number>) => items.filter((item) => isUnread(item, seen));

export function markSeen(seen: Record<string, number>, items: Notification[]): Record<string, number> {
  const next = { ...seen };
  for (const item of items) next[item.key] = item.count;
  return next;
}

/** Forget groups that are gone, so what is kept in storage does not grow with every Run ever seen. */
export function pruneSeen(seen: Record<string, number>, items: Notification[]): Record<string, number> {
  const alive = new Set(items.map((item) => item.key));
  return Object.fromEntries(Object.entries(seen).filter(([key]) => alive.has(key)));
}

/**
 * The critical groups that appeared since the last look. `known` is null before the first look: what was already there when the console opened is
 * not announced. Returns the groups to announce (the caller makes one pop-up of them) and the set to remember.
 */
export function announce(known: Set<string> | null, items: Notification[]): { fresh: Notification[]; next: Set<string> } {
  const next = new Set(items.map((item) => item.key));
  if (known === null) return { fresh: [], next };
  return { fresh: items.filter((item) => item.severity === "critical" && !known.has(item.key)), next };
}
