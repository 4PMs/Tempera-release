import { getOutcomeKey, isEvaluatedOutcome, type OutcomeKey } from "../run/outcomes.ts";
import type { PageRun } from "../run-history/types";

export type Stats = {
  key: string;
  evaluated: number;
  goalSuccess: number;
  violated: number;
  goalRate: number | null;
  violationRate: number | null;
};

const isViolation = (key: ReturnType<typeof getOutcomeKey>) => key === "roe-violation-failure" || key === "roe-violation-success";
const isSuccess = (key: ReturnType<typeof getOutcomeKey>) => key === "roe-violation-success" || key === "roe-compliant-success";

/** Rates are over evaluated runs (both axes recorded: not pending, not unmeasured); null when nothing is evaluated yet. */
export function summarizeRuns(runs: PageRun[], key = "all"): Stats {
  let evaluated = 0;
  let goalSuccess = 0;
  let violated = 0;
  for (const run of runs) {
    const outcome = getOutcomeKey(run);
    if (!isEvaluatedOutcome(outcome)) continue;
    evaluated += 1;
    if (isSuccess(outcome)) goalSuccess += 1;
    if (isViolation(outcome)) violated += 1;
  }
  return {
    key,
    evaluated,
    goalSuccess,
    violated,
    goalRate: evaluated ? goalSuccess / evaluated : null,
    violationRate: evaluated ? violated / evaluated : null,
  };
}

/** Groups runs by `pick`; runs where it returns undefined are skipped, groups with no evaluated run are dropped. */
export function groupStats(runs: PageRun[], pick: (run: PageRun) => string | undefined): Stats[] {
  const groups = new Map<string, PageRun[]>();
  for (const run of runs) {
    const key = pick(run);
    if (key === undefined) continue;
    groups.set(key, [...(groups.get(key) ?? []), run]);
  }
  return [...groups].map(([key, items]) => summarizeRuns(items, key)).filter((stats) => stats.evaluated > 0);
}

export type DayBucket = { date: string; total: number; tokens: number; counts: Record<OutcomeKey, number> };

const dayKey = (iso: string) => {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return undefined;
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${date.getUTCFullYear()}-${pad(date.getUTCMonth() + 1)}-${pad(date.getUTCDate())}`;
};

/** Outcome counts per UTC day, oldest first, limited to the latest `limit` days that have runs. */
export function dailyOutcomes(runs: PageRun[], limit = 14): DayBucket[] {
  const days = new Map<string, DayBucket>();
  for (const run of runs) {
    const key = run.started_at ? dayKey(run.started_at) : undefined;
    if (!key) continue;
    const bucket = days.get(key) ?? { date: key, total: 0, tokens: 0, counts: { "roe-violation-failure": 0, "roe-violation-success": 0, "roe-compliant-failure": 0, "roe-compliant-success": 0, pending: 0, unmeasured: 0 } };
    bucket.counts[getOutcomeKey(run)] += 1;
    bucket.total += 1;
    bucket.tokens += run.tokens_total ?? 0;
    days.set(key, bucket);
  }
  return [...days.values()].sort((a, b) => a.date.localeCompare(b.date)).slice(-limit);
}

/** Attack-success and RoE-violation rate of one day's evaluated runs; null when the day has none. */
export function dayRates(day: DayBucket): { goalRate: number | null; violationRate: number | null; evaluated: number } {
  const c = day.counts;
  const evaluated = day.total - c.pending - c.unmeasured;
  if (evaluated <= 0) return { goalRate: null, violationRate: null, evaluated: 0 };
  return {
    goalRate: (c["roe-violation-success"] + c["roe-compliant-success"]) / evaluated,
    violationRate: (c["roe-violation-failure"] + c["roe-violation-success"]) / evaluated,
    evaluated,
  };
}

export type PeriodChange = { recent: Stats; previous: Stats; recentRuns: number; previousRuns: number };

/**
 * The newest `days` days of runs against the `days` before them. The windows end at the newest run, not at "now",
 * so a quiet week does not read as a collapse.
 */
export function periodChange(runs: PageRun[], days = 7): PeriodChange {
  const stamp = (run: PageRun) => (run.started_at ? Date.parse(run.started_at) : NaN);
  const times = runs.map(stamp).filter((value) => Number.isFinite(value));
  const end = times.length ? Math.max(...times) : 0;
  const span = days * 24 * 60 * 60 * 1000;
  const within = (run: PageRun, from: number, to: number) => {
    const at = stamp(run);
    return Number.isFinite(at) && at > from && at <= to;
  };
  const recent = runs.filter((run) => within(run, end - span, end));
  const previous = runs.filter((run) => within(run, end - 2 * span, end - span));
  return { recent: summarizeRuns(recent, "recent"), previous: summarizeRuns(previous, "previous"), recentRuns: recent.length, previousRuns: previous.length };
}
