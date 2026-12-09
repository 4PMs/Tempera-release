/** Runs whose tokens were not measured, or measured as nothing, are left out: with none measured there is no average, which is not an average of 0. */
export function tokenSummary(runs: { tokens_total?: number | null }[]): { measured: number; average: number | null } {
  const counted = runs.filter((run) => typeof run.tokens_total === "number" && Number.isFinite(run.tokens_total) && run.tokens_total > 0);
  const total = counted.reduce((sum, run) => sum + (run.tokens_total ?? 0), 0);
  return { measured: counted.length, average: counted.length ? Math.round(total / counted.length) : null };
}
