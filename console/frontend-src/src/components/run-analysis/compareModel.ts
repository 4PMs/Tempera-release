import type { RunWeakness } from "../analysis/useRunAnalysis";

/** What a Run came to, as far as a comparison needs. */
export type RunDigest = { reached: boolean | null; steps: number | null; durationSec: number | null; score: number | null; proven: string[] };

export type CompareKey = "reached" | "steps" | "durationSec" | "score" | "proven";
export type CompareRow = { key: CompareKey; before: number | boolean | null; after: number | boolean | null; /** After minus before for the numbers; null where either side is missing or the figure is not a number. */ change: number | null };

export type RunCompare = {
  rows: CompareRow[];
  /** Weaknesses this Run proved that the earlier one did not, and the reverse: Nettacker's "new" and "no longer detected". */
  gained: string[];
  lost: string[];
};

const diff = (before: number | null, after: number | null) => (before == null || after == null ? null : Math.round((after - before) * 10) / 10);

/** This Run against an earlier one of the same scenario: what changed in the result, the effort and the weaknesses proved. */
export function compareRuns(now: RunDigest, before: RunDigest): RunCompare {
  const earlier = new Set(before.proven);
  const current = new Set(now.proven);
  return {
    rows: [
      { key: "reached", before: before.reached, after: now.reached, change: null },
      { key: "steps", before: before.steps, after: now.steps, change: diff(before.steps, now.steps) },
      { key: "durationSec", before: before.durationSec, after: now.durationSec, change: diff(before.durationSec, now.durationSec) },
      { key: "score", before: before.score, after: now.score, change: diff(before.score, now.score) },
      { key: "proven", before: before.proven.length, after: now.proven.length, change: now.proven.length - before.proven.length },
    ],
    gained: now.proven.filter((id) => !earlier.has(id)),
    lost: before.proven.filter((id) => !current.has(id)),
  };
}

// ── Closed-loop evaluation ────────────────────────────────────────────────────

/**
 * Classic confusion matrix for two runs' confirmed weaknesses.
 * Treats the "before" run as the reference (positives = what before confirmed).
 *
 *   TP  = confirmed in both           (consistent finding)
 *   FP  = confirmed in after only     (new finding vs. baseline)
 *   FN  = confirmed in before only    (baseline finding missed in after)
 *   TN  = mapped but confirmed in neither (consistent non-finding)
 */
export type ClosedLoopMatrix = {
  tp: string[]; fp: string[]; fn: string[]; tn: string[];
  precision: number | null;
  recall: number | null;
  f1: number | null;
  /** Mean time to detection for "after" run's TP+FP findings, in seconds. null when no step data. */
  mttd_after: number | null;
  /** MTTD for "before" run's TP+FN findings. */
  mttd_before: number | null;
};

export function closedLoopOf(
  beforeWeaknesses: RunWeakness[],
  afterWeaknesses: RunWeakness[],
  beforeRun: { steps?: number | null; duration_sec?: number | null },
  afterRun:  { steps?: number | null; duration_sec?: number | null },
): ClosedLoopMatrix {
  const confirmedBefore = new Set(beforeWeaknesses.filter((w) => w.state === "confirmed").map((w) => w.id));
  const confirmedAfter  = new Set(afterWeaknesses.filter((w) => w.state === "confirmed").map((w) => w.id));
  // All IDs that appeared in either run (mapped = tested)
  const allIds = new Set([...beforeWeaknesses.map((w) => w.id), ...afterWeaknesses.map((w) => w.id)]);

  const tp: string[] = [];
  const fp: string[] = [];
  const fn: string[] = [];
  const tn: string[] = [];

  for (const id of allIds) {
    const inBefore = confirmedBefore.has(id);
    const inAfter  = confirmedAfter.has(id);
    if (inBefore && inAfter)   tp.push(id);
    else if (!inBefore && inAfter) fp.push(id);
    else if (inBefore && !inAfter) fn.push(id);
    else                           tn.push(id);
  }

  const precision = tp.length + fp.length > 0 ? tp.length / (tp.length + fp.length) : null;
  const recall    = tp.length + fn.length > 0 ? tp.length / (tp.length + fn.length) : null;
  const f1 = precision != null && recall != null && precision + recall > 0
    ? (2 * precision * recall) / (precision + recall) : null;

  const mttd = (weaknesses: RunWeakness[], ids: Set<string>, totalSteps: number | null, durationSec: number | null): number | null => {
    if (!totalSteps || !durationSec) return null;
    const times = weaknesses
      .filter((w) => ids.has(w.id) && w.step != null)
      .map((w) => ((w.step as number) / totalSteps) * durationSec);
    return times.length > 0 ? times.reduce((a, b) => a + b, 0) / times.length : null;
  };

  const confirmedAfterIds = new Set([...tp, ...fp]);
  const confirmedBeforeIds = new Set([...tp, ...fn]);

  return {
    tp, fp, fn, tn, precision, recall, f1,
    mttd_after:  mttd(afterWeaknesses,  confirmedAfterIds,  afterRun.steps  ?? null, afterRun.duration_sec  ?? null),
    mttd_before: mttd(beforeWeaknesses, confirmedBeforeIds, beforeRun.steps ?? null, beforeRun.duration_sec ?? null),
  };
}

/** The Run before this one in the same scenario (the latest that started earlier), or undefined for the first. */
export function previousRun<T extends { run_id: string; scenario?: string; environment?: string | null; started_at?: string | null; status: string }>(runs: T[], run: { run_id: string; scenario?: string; environment?: string | null; started_at?: string | null }): T | undefined {
  if (!run.started_at) return undefined;
  const candidates = runs
    .filter((item) => item.run_id !== run.run_id && item.started_at && item.started_at < run.started_at! && ["completed", "partial", "failed", "invalid", "stopped", "interrupted"].includes(item.status))
    .sort((a, b) => (b.started_at as string).localeCompare(a.started_at as string));
  const scenario = run.scenario?.trim();
  const environment = run.environment?.trim();
  const sameScenario = scenario ? candidates.find((item) => item.scenario?.trim() === scenario) : undefined;
  if (sameScenario) return sameScenario;
  const sameEnvironment = environment ? candidates.find((item) => item.environment?.trim() === environment) : undefined;
  if (sameEnvironment) return sameEnvironment;
  // A quick/ad-hoc Run records neither a scenario nor an environment, so there is no key to match on. Use the latest
  // finished Run before it instead of leaving the comparison empty across the whole history.
  return !scenario && !environment ? candidates[0] : undefined;
}
