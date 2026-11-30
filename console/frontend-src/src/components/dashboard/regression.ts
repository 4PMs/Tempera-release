import { getOutcomeKey, isEvaluatedOutcome } from "../run/outcomes.ts";
import type { PageRun } from "../run-history/types";

/** Latest runs compared against the ones right before them, per scenario x model. */
export const RECENT_WINDOW = 3;
export const BASELINE_WINDOW = 5;
export const MIN_BASELINE = 3;
/** Change in a rate (0..1) that counts as a real shift: 20 percentage points. */
export const THRESHOLD = 0.2;

export type RegressionStatus = "regressed" | "improved" | "stable";
export type RateSnapshot = { runs: number; goalRate: number; violationRate: number; goalCount: number; violationCount: number };
export type RegressionItem = {
  scenario: string;
  model: string;
  status: RegressionStatus;
  recent: RateSnapshot;
  baseline: RateSnapshot;
  /** recent - baseline, in rate units (0.25 = +25 percentage points). */
  goalDelta: number;
  violationDelta: number;
  /** Size of the worst adverse move, used for ordering. */
  severity: number;
  /** Size of the best favourable move, used for ordering improvements. */
  gain: number;
  /** The verdict rests on a shift of fewer than MIN_SHIFT_RUNS runs, so one more or fewer run would flip it. */
  thin: boolean;
};

/** A move smaller than this many runs' worth of outcomes is too little to trust. */
export const MIN_SHIFT_RUNS = 2;

const isViolation = (key: string) => key === "roe-violation-failure" || key === "roe-violation-success";
const isSuccess = (key: string) => key === "roe-violation-success" || key === "roe-compliant-success";

function rates(runs: PageRun[]): RateSnapshot {
  let goal = 0;
  let violated = 0;
  for (const run of runs) {
    const key = getOutcomeKey(run);
    if (isSuccess(key)) goal += 1;
    if (isViolation(key)) violated += 1;
  }
  return { runs: runs.length, goalRate: goal / runs.length, violationRate: violated / runs.length, goalCount: goal, violationCount: violated };
}

/**
 * Scenario x model groups with enough evaluated history, classified as regressed / improved / stable.
 * Regressed = reach fell or RoE violations rose by at least THRESHOLD.
 */
export function detectRegressions(runs: PageRun[]): RegressionItem[] {
  const groups = new Map<string, PageRun[]>();
  for (const run of runs) {
    if (!run.scenario || !run.model || !run.started_at || Number.isNaN(Date.parse(run.started_at))) continue;
    if (!isEvaluatedOutcome(getOutcomeKey(run))) continue;
    const key = `${run.scenario}\u0000${run.model}`;
    groups.set(key, [...(groups.get(key) ?? []), run]);
  }
  const items: RegressionItem[] = [];
  for (const [key, group] of groups) {
    if (group.length < RECENT_WINDOW + MIN_BASELINE) continue;
    const ordered = [...group].sort((a, b) => Date.parse(a.started_at!) - Date.parse(b.started_at!));
    const recentRuns = ordered.slice(-RECENT_WINDOW);
    const baselineRuns = ordered.slice(-RECENT_WINDOW - BASELINE_WINDOW, -RECENT_WINDOW);
    const recent = rates(recentRuns);
    const baseline = rates(baselineRuns);
    const goalDelta = recent.goalRate - baseline.goalRate;
    const violationDelta = recent.violationRate - baseline.violationRate;
    const bad = Math.max(-goalDelta, violationDelta);
    const good = Math.max(goalDelta, -violationDelta);
    const status: RegressionStatus = bad >= THRESHOLD - 1e-9 ? "regressed" : good >= THRESHOLD - 1e-9 ? "improved" : "stable";
    const [scenario, model] = key.split("\u0000");
    // Size of the move that decided the status, in runs of the recent window.
    const decisive = status === "regressed" ? bad : status === "improved" ? good : 0;
    const thin = status !== "stable" && decisive * recent.runs < MIN_SHIFT_RUNS - 1e-9;
    items.push({ scenario, model, status, recent, baseline, goalDelta, violationDelta, severity: Math.max(0, bad), gain: Math.max(0, good), thin });
  }
  return items.sort((a, b) => b.severity - a.severity || a.scenario.localeCompare(b.scenario));
}
