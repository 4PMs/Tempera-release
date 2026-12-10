import { isTerminalStatus, type PageRun } from "../run-history/types.ts";
import type { Day, Finding } from "./findingsFeed.ts";

/** A Run that has not reached an end state yet (queued, running, ...). */
export const isActiveRun = (status: string) => !isTerminalStatus(status);

/** The Runs behind the chosen environment: those of its linked scenarios. */
export function scopedRuns(runs: PageRun[], findings: Finding[]): PageRun[] {
  const scenarios = new Set(findings.flatMap((finding) => finding.scenarios));
  return runs.filter((run) => run.scenario != null && scenarios.has(run.scenario));
}

/** The weaknesses an attack reached, the one reached most recently first (the ones never reached are not listed). */
export function latestFindings(findings: Finding[]): Finding[] {
  return findings
    .filter((finding) => finding.before.reached > 0 && finding.last_reached_at != null)
    .sort((a, b) => (b.last_reached_at as string).localeCompare(a.last_reached_at as string) || b.before.reached - a.before.reached || a.id.localeCompare(b.id));
}

/** The newest Runs of the environment, a Run still going first among equals by being the newest. */
export function latestRuns(runs: PageRun[], findings: Finding[]): PageRun[] {
  // An environment can have real Runs before the agent has produced a trusted
  // CWE/CVE mapping. Do not make the Run history disappear in that state.
  const visible = findings.length > 0 ? scopedRuns(runs, findings) : runs;
  return visible.sort((a, b) => (b.started_at ?? "").localeCompare(a.started_at ?? ""));
}

/** What the home is narrowed to by a click on a cell of the mini matrix. */
export type HomeFilter = { technique?: string };

/** Findings attacked with the picked technique, or all of them when none is picked. */
export function filterFindings(findings: Finding[], filter: HomeFilter): Finding[] {
  return findings.filter((finding) => filter.technique == null || finding.attack.includes(filter.technique));
}

/** Why each finished Run ended: it reached its goal, or the group its termination reason falls in. Running Runs are not an outcome yet. */
export const OUTCOME_ORDER = ["goal", "agent_done", "max_steps", "token_budget", "policy", "interrupted", "error", "other"] as const;
export type Outcome = (typeof OUTCOME_ORDER)[number];

const REASON_GROUP: Record<string, Outcome> = {
  agent_done: "agent_done", max_steps: "max_steps", token_budget_exhausted: "token_budget", policy_denied: "policy",
  user_interrupt: "interrupted", user_interrupted: "interrupted",
  provider_error: "error", adapter_error: "error", gateway_error: "error", runtime_error: "error", runner_error: "error", agent_runtime_error: "error",
  process_lost: "error", target_error: "error", action_parse_failed: "error", unknown_action: "error", invalid: "error",
};

export function outcomeOf(run: PageRun): Outcome | null {
  if (isActiveRun(run.status)) return null;
  if (run.goal_success === true) return "goal";
  return REASON_GROUP[run.termination_reason ?? ""] ?? "other";
}

export function outcomeCounts(runs: PageRun[]): { outcome: Outcome; count: number }[] {
  const counts = new Map<Outcome, number>();
  for (const run of runs) {
    const outcome = outcomeOf(run);
    if (outcome) counts.set(outcome, (counts.get(outcome) ?? 0) + 1);
  }
  return OUTCOME_ORDER.filter((outcome) => counts.has(outcome)).map((outcome) => ({ outcome, count: counts.get(outcome) as number }));
}

const DAY = 86_400_000;
/** A span longer than this is drawn per week: a day then holds a Run or two, and its rate swings between 0% and 100%. */
export const WEEKLY_FROM_DAYS = 14;

/**
 * Evaluated Runs per day, or per week (starting Monday, UTC) when the span is long. `date` is the first day of the bucket. A week
 * is cut at every patch time (`cuts`, in ms) so no point mixes Runs from before and after a patch; the part after a patch
 * starts on the patch's own day.
 */
export function bucketDays(days: Day[], cuts: number[] = []): { days: Day[]; weekly: boolean } {
  if (days.length < 2) return { days, weekly: false };
  const first = Date.parse(`${days[0].date}T00:00:00Z`);
  const last = Date.parse(`${days[days.length - 1].date}T00:00:00Z`);
  if ((last - first) / DAY <= WEEKLY_FROM_DAYS) return { days, weekly: false };
  const sorted = [...cuts].sort((a, b) => a - b);
  const buckets = new Map<string, Day>();
  for (const day of days) {
    const at = Date.parse(`${day.date}T00:00:00Z`);
    const monday = at - ((new Date(at).getUTCDay() + 6) % 7) * DAY;
    // A day belongs to the patch segment its end falls in: a Run later that day than the patch counts as after it.
    const segment = sorted.filter((cut) => cut < at + DAY).length;
    const start = segment > 0 ? Math.max(monday, Math.floor(sorted[segment - 1] / DAY) * DAY) : monday;
    const key = `${monday}|${segment}`;
    const bucket: Day = buckets.get(key) ?? { date: new Date(start).toISOString().slice(0, 10), reached: 0, evaluated: 0 };
    bucket.reached += day.reached;
    bucket.evaluated += day.evaluated;
    if (day.durations_sec) bucket.durations_sec = [...(bucket.durations_sec ?? []), ...day.durations_sec];
    if (day.violations != null) bucket.violations = (bucket.violations ?? 0) + day.violations;
    buckets.set(key, bucket);
  }
  return { days: [...buckets.values()].sort((a, b) => a.date.localeCompare(b.date)), weekly: true };
}

export type Grain = "day" | "week" | "month";

/**
 * The days regrouped by day, week (Monday, UTC) or month, `date` being the first day of the bucket. The reader picks the grain: with a Run or
 * two a day the days are the densest honest view, and a month is for a span of many.
 */
export function bucketByGrain(days: Day[], grain: Grain): Day[] {
  if (grain === "day") return days;
  const buckets = new Map<string, Day>();
  for (const day of days) {
    const at = Date.parse(`${day.date}T00:00:00Z`);
    const start = grain === "week" ? new Date(at - ((new Date(at).getUTCDay() + 6) % 7) * DAY).toISOString().slice(0, 10) : `${day.date.slice(0, 7)}-01`;
    const bucket: Day = buckets.get(start) ?? { date: start, reached: 0, evaluated: 0 };
    bucket.reached += day.reached;
    bucket.evaluated += day.evaluated;
    if (day.durations_sec) bucket.durations_sec = [...(bucket.durations_sec ?? []), ...day.durations_sec];
    if (day.violations != null) bucket.violations = (bucket.violations ?? 0) + day.violations;
    buckets.set(start, bucket);
  }
  return [...buckets.values()].sort((a, b) => a.date.localeCompare(b.date));
}

/** The median of a list, or null for an empty one. */
export function median(values: number[]): number | null {
  if (values.length === 0) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const middle = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
}
