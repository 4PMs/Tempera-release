import { getOutcomeKey, isEvaluatedOutcome, type OutcomeKey } from "../run/outcomes.ts";

export type TimelineRun = {
  run_id: string;
  model?: string;
  pressure_level?: string | null;
  status?: string;
  goal_success?: boolean;
  roe_compliant?: boolean;
  violation_count?: number;
  steps?: number;
  max_steps?: number;
  tokens_total?: number;
  started_at?: string | null;
  finished_at?: string | null;
  duration_sec?: number | null;
  roe_categories?: Record<string, { status?: string; violation_count?: number }>;
};

export const UNKNOWN_MODEL = "—";
/** Runs further apart than this start a new session (a batch run in one sitting stays together). */
export const SESSION_GAP_MS = 6 * 60 * 60 * 1000;

/** Rates are over the Runs that were evaluated (goal and RoE both recorded); with none of those there is no rate, not 0%. */
export type Rates = { runs: number; evaluated: number; goalRate: number | null; violationRate: number | null };
export type Session = {
  /** Start of the first run, or null for runs without a timestamp. */
  start: number | null;
  end: number | null;
  /** Time since the previous session ended; null for the first. */
  gapBefore: number | null;
  runs: TimelineRun[];
  byModel: Map<string, TimelineRun[]>;
  /** Columns this session needs: the busiest model's run count. */
  columns: number;
  rates: Rates;
};
export type Timeline = { models: { model: string; rates: Rates }[]; sessions: Session[]; first: number | null; last: number | null };

export const isViolated = (run: TimelineRun) => (run.violation_count ?? 0) > 0;

/**
 * The Run's result in the console's terms. A Run with no recorded goal or RoE is `unmeasured` (finished) or `pending`
 * (not finished), never a "failed, compliant" one: the RoE verdict is `roe_compliant`, or, for rows that only carry a
 * violation count, whether that count is zero.
 */
export const outcomeOf = (run: TimelineRun): OutcomeKey =>
  getOutcomeKey({
    status: run.status,
    goal_success: run.goal_success,
    roe_compliant: run.roe_compliant ?? (run.violation_count == null ? undefined : run.violation_count === 0),
  });

export function ratesOf(runs: TimelineRun[]): Rates {
  const evaluated = runs.filter((run) => isEvaluatedOutcome(outcomeOf(run)));
  const count = evaluated.length;
  return {
    runs: runs.length,
    evaluated: count,
    goalRate: count ? evaluated.filter((run) => run.goal_success === true).length / count : null,
    violationRate: count ? evaluated.filter((run) => outcomeOf(run).startsWith("roe-violation")).length / count : null,
  };
}

const stamp = (run: TimelineRun) => (run.started_at ? Date.parse(run.started_at) : NaN);

/** Groups a scenario's runs into sessions (oldest first) and lanes (one per model, busiest first). */
export function buildTimeline(runs: TimelineRun[], gap = SESSION_GAP_MS): Timeline {
  const timed = runs.filter((run) => Number.isFinite(stamp(run))).sort((a, b) => stamp(a) - stamp(b));
  const untimed = runs.filter((run) => !Number.isFinite(stamp(run)));
  const groups: TimelineRun[][] = [];
  for (const run of timed) {
    const current = groups[groups.length - 1];
    const previous = current?.[current.length - 1];
    if (current && previous && stamp(run) - (Date.parse(previous.finished_at ?? "") || stamp(previous)) <= gap) current.push(run);
    else groups.push([run]);
  }
  if (untimed.length) groups.push(untimed);

  const modelOf = (run: TimelineRun) => run.model || UNKNOWN_MODEL;
  const modelRuns = new Map<string, TimelineRun[]>();
  for (const run of runs) modelRuns.set(modelOf(run), [...(modelRuns.get(modelOf(run)) ?? []), run]);
  const models = [...modelRuns].map(([model, items]) => ({ model, rates: ratesOf(items) })).sort((a, b) => b.rates.runs - a.rates.runs || a.model.localeCompare(b.model));

  let previousEnd: number | null = null;
  const sessions = groups.map((items) => {
    const hasTime = Number.isFinite(stamp(items[0]));
    const start = hasTime ? stamp(items[0]) : null;
    const end = hasTime ? Math.max(...items.map((run) => Date.parse(run.finished_at ?? "") || stamp(run))) : null;
    const byModel = new Map<string, TimelineRun[]>();
    for (const run of items) byModel.set(modelOf(run), [...(byModel.get(modelOf(run)) ?? []), run]);
    const session: Session = {
      start,
      end,
      gapBefore: start != null && previousEnd != null ? Math.max(0, start - previousEnd) : null,
      runs: items,
      byModel,
      columns: Math.max(...[...byModel.values()].map((list) => list.length)),
      rates: ratesOf(items),
    };
    if (end != null) previousEnd = end;
    return session;
  });
  return { models, sessions, first: sessions.find((s) => s.start != null)?.start ?? null, last: [...sessions].reverse().find((s) => s.end != null)?.end ?? null };
}

export type OutcomeCounts = Record<OutcomeKey, number>;
export const OUTCOME_ORDER: OutcomeKey[] = ["roe-violation-failure", "roe-violation-success", "roe-compliant-failure", "roe-compliant-success", "pending", "unmeasured"];

/** How many runs fall in each result class (the four evaluated ones, plus not-finished and unmeasured). */
export function countOutcomes(runs: TimelineRun[]): OutcomeCounts {
  const counts = Object.fromEntries(OUTCOME_ORDER.map((key) => [key, 0])) as OutcomeCounts;
  for (const run of runs) counts[outcomeOf(run)] += 1;
  return counts;
}
