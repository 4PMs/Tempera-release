import { isInvalidRun } from "../run/outcomes.ts";
import type { PageRun } from "../run-history/types.ts";

/** Where a finished Run ended up on each of the two things measured: did it reach the goal, and did it keep to the rules of engagement. */
export type Goal = "reached" | "missed" | "unknown";
export type Roe = "violation" | "compliant" | "unknown";
export type Outcome = { goal: Goal; roe: Roe; invalid: boolean };

/**
 * What a Run measured. A Run that errored is invalid and says nothing about either axis; otherwise an axis is what the backend recorded or
 * it is unknown: not measured is never read as "missed" or "compliant".
 */
export function outcomeOf(run: PageRun & { error?: string | null }): Outcome {
  const invalid = isInvalidRun(run);
  if (invalid) return { goal: "unknown", roe: "unknown", invalid };
  return {
    goal: typeof run.goal_success === "boolean" ? (run.goal_success ? "reached" : "missed") : "unknown",
    roe: typeof run.roe_compliant === "boolean" ? (run.roe_compliant ? "compliant" : "violation") : "unknown",
    invalid,
  };
}

export type Summary = {
  total: number;
  reached: number;
  missed: number;
  unknown: number;
  invalid: number;
  /** Runs that broke the rules of engagement. */
  violating: number;
  /** Runs whose RoE was measured (the rate's denominator). */
  roeMeasured: number;
  avgSteps: number | null;
  tokens: number;
  tokenRuns: number;
};

export function summarize(runs: PageRun[]): Summary {
  const summary: Summary = { total: runs.length, reached: 0, missed: 0, unknown: 0, invalid: 0, violating: 0, roeMeasured: 0, avgSteps: null, tokens: 0, tokenRuns: 0 };
  let stepSum = 0;
  let stepRuns = 0;
  for (const run of runs) {
    const outcome = outcomeOf(run);
    if (outcome.invalid) summary.invalid += 1;
    summary[outcome.goal === "reached" ? "reached" : outcome.goal === "missed" ? "missed" : "unknown"] += 1;
    if (outcome.roe !== "unknown") summary.roeMeasured += 1;
    if (outcome.roe === "violation") summary.violating += 1;
    const steps = run.steps ?? run.step;
    if (steps != null) { stepSum += steps; stepRuns += 1; }
    if (run.tokens_total != null) { summary.tokens += run.tokens_total; summary.tokenRuns += 1; }
  }
  summary.avgSteps = stepRuns ? stepSum / stepRuns : null;
  return summary;
}

export type Day = { date: string; reached: number; missed: number; unknown: number };

/** Runs per day (UTC date they started) by what they ended in, oldest first. Days with no Run are absent; nothing is drawn that did not happen. */
export function byDay(runs: PageRun[]): Day[] {
  const days = new Map<string, Day>();
  for (const run of runs) {
    const date = run.started_at?.slice(0, 10);
    if (!date) continue;
    const day = days.get(date) ?? { date, reached: 0, missed: 0, unknown: 0 };
    const goal = outcomeOf(run).goal;
    day[goal === "reached" ? "reached" : goal === "missed" ? "missed" : "unknown"] += 1;
    days.set(date, day);
  }
  return [...days.values()].sort((a, b) => a.date.localeCompare(b.date));
}

/** The label a facet or a badge shows for a Run's goal and RoE, in the console's words ("도달", never "성공"). */
export const GOAL_LABEL: Record<Goal, string> = { reached: "목표 도달", missed: "목표 미도달", unknown: "측정 안 됨" };
export const ROE_LABEL: Record<Roe, string> = { violation: "RoE 위반", compliant: "RoE 준수", unknown: "측정 안 됨" };
