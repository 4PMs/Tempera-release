import type { PageRun } from "./types";

/** Steps a run has taken so far (live `step` while running, else final `steps`), capped by its limit. */
export const runProgress = (run: PageRun) => Math.min(run.step ?? run.steps ?? 0, run.max_steps ?? Infinity);

const MIN_PERCENT = 8;

/**
 * Bar height in percent for each run, proportional to steps taken and scaled
 * to the longest run in the window. A run with no steps yet keeps a small
 * stub so it stays visible.
 */
export function trendHeights(runs: PageRun[]): number[] {
  const peak = Math.max(1, ...runs.map(runProgress));
  return runs.map((run) => Math.max(MIN_PERCENT, Math.round((runProgress(run) / peak) * 100)));
}
