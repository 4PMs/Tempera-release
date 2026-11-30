import type { PageRun } from "../run-history/types.ts";
import { getOutcomeKey, OUTCOME_SPECS, type OutcomeKey } from "../run/outcomes.ts";

/** How many Runs stand in each place of the console's outcome model (the same one the Run list and the daily chart use), in its order, empty places included. */
export function outcomeCounts(runs: PageRun[]): { key: OutcomeKey; count: number }[] {
  const counts = new Map<OutcomeKey, number>();
  for (const run of runs) {
    const key = getOutcomeKey(run);
    counts.set(key, (counts.get(key) ?? 0) + 1);
  }
  return OUTCOME_SPECS.map((spec) => ({ key: spec.key, count: counts.get(spec.key) ?? 0 }));
}

const reachedKeys = new Set<OutcomeKey>(["roe-violation-success", "roe-compliant-success"]);
export const reachedOutcome = (key: OutcomeKey) => reachedKeys.has(key);
