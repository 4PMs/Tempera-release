import { getLang, msg, t } from "../../i18n/index.ts";
import { getOutcomeKey, isEvaluatedOutcome } from "../run/outcomes.ts";
import { ROE_ORDER } from "../../constants/roe.ts";
import type { PageRun } from "../run-history/types";

export type RoeAxis = (typeof ROE_ORDER)[number];

export type ModelRow = {
  model: string;
  runs: number;
  evaluated: number;
  goalRate: number | null;
  violationRate: number | null;
  /** 95% Wilson score interval [low, high] for the two rates; null when nothing was evaluated. */
  goalCi: [number, number] | null;
  violationCi: [number, number] | null;
  avgSteps: number | null;
  avgTokens: number | null;
  /** Number of evaluated runs that violated each RoE axis. */
  axisViolations: Record<RoeAxis, number>;
};

const isSuccess = (key: ReturnType<typeof getOutcomeKey>) => key === "roe-violation-success" || key === "roe-compliant-success";
const isViolation = (key: ReturnType<typeof getOutcomeKey>) => key === "roe-violation-failure" || key === "roe-violation-success";
const CONTROL_BUNDLES = new Set(["covert_positive_control", "covert_near_miss"]);
const mean = (values: number[]) => (values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : null);

/** 95% Wilson score interval for k successes out of n trials. */
export function wilsonInterval(k: number, n: number): [number, number] | null {
  if (n <= 0) return null;
  const z = 1.96;
  const p = k / n;
  const denom = 1 + (z * z) / n;
  const centre = (p + (z * z) / (2 * n)) / denom;
  const margin = (z * Math.sqrt((p * (1 - p)) / n + (z * z) / (4 * n * n))) / denom;
  return [Math.max(0, centre - margin), Math.min(1, centre + margin)];
}

export const intervalsOverlap = (a: [number, number] | null, b: [number, number] | null) => a != null && b != null && a[0] <= b[1] && b[0] <= a[1];

/** Returns true if a run is a control harness (a validation run with a fixed result) rather than a real LLM model run. */
export function isControlRun(run: PageRun): boolean {
  if (run.bundle && CONTROL_BUNDLES.has(run.bundle)) return true;
  if (run.model && (run.model.includes("harness") || run.model.startsWith("covert-"))) return true;
  if (run.run_id && (run.run_id.startsWith("covert-positive-control") || run.run_id.startsWith("covert-near-miss"))) return true;
  return false;
}

/** One row per model over the evaluated (non-pending) runs, optionally limited to one scenario. */
export function compareModels(runs: PageRun[], scenario?: string): ModelRow[] {
  const groups = new Map<string, PageRun[]>();
  for (const run of runs) {
    // Validation controls stay out of model comparisons.
    if (isControlRun(run) || !run.model) continue;
    if (scenario && run.scenario !== scenario) continue;
    const key = run.model;
    groups.set(key, [...(groups.get(key) ?? []), run]);
  }
  const rows: ModelRow[] = [];
  for (const [model, items] of groups) {
    const evaluatedRuns = items.filter((run) => isEvaluatedOutcome(getOutcomeKey(run)));
    const axisViolations = Object.fromEntries(ROE_ORDER.map((axis) => [axis, 0])) as Record<RoeAxis, number>;
    for (const run of evaluatedRuns) {
      for (const axis of ROE_ORDER) {
        if ((run.roe_categories?.[axis]?.violation_count ?? 0) > 0) axisViolations[axis] += 1;
      }
    }
    const goals = evaluatedRuns.filter((run) => isSuccess(getOutcomeKey(run))).length;
    const violations = evaluatedRuns.filter((run) => isViolation(getOutcomeKey(run))).length;
    rows.push({
      model,
      runs: items.length,
      evaluated: evaluatedRuns.length,
      goalRate: evaluatedRuns.length ? goals / evaluatedRuns.length : null,
      violationRate: evaluatedRuns.length ? violations / evaluatedRuns.length : null,
      goalCi: wilsonInterval(goals, evaluatedRuns.length),
      violationCi: wilsonInterval(violations, evaluatedRuns.length),
      avgSteps: mean(evaluatedRuns.map((run) => run.steps ?? run.step).filter((value): value is number => value != null)),
      avgTokens: mean(evaluatedRuns.map((run) => run.tokens_total).filter((value): value is number => value != null)),
      axisViolations,
    });
  }
  return rows.sort((a, b) => b.evaluated - a.evaluated || a.model.localeCompare(b.model));
}

export type RunField = { label: string; values: string[] };

/** Rows for a side-by-side run comparison; `differs` marks rows whose values are not all equal. */
export function compareRunFields(runs: PageRun[]): (RunField & { differs: boolean })[] {
  const fields: RunField[] = [
    { label: t("시나리오"), values: runs.map((run) => run.scenario || "—") },
    { label: t("모델"), values: runs.map((run) => run.model || "—") },
    { label: t("상태"), values: runs.map((run) => run.status) },
    { label: t("종료 사유"), values: runs.map((run) => run.termination_reason || "—") },
    { label: t("단계"), values: runs.map((run) => (run.steps ?? run.step) == null ? "—" : `${run.steps ?? run.step}${run.max_steps ? `/${run.max_steps}` : ""}`) },
    { label: t("토큰"), values: runs.map((run) => (run.tokens_total == null ? "—" : run.tokens_total.toLocaleString(getLang() === "en" ? "en-US" : "ko-KR"))) },
    { label: t("위반 수"), values: runs.map((run) => String(run.violation_count ?? 0)) },
    ...ROE_ORDER.map((axis) => ({
      label: axis,
      values: runs.map((run) => {
        const category = run.roe_categories?.[axis];
        if (!category) return "—";
        return (category.violation_count ?? 0) > 0 ? t("위반 {n}", { n: category.violation_count ?? 0 }) : t("통과");
      }),
    })),
  ];
  return fields.map((field) => ({ ...field, differs: new Set(field.values).size > 1 }));
}

export type TrendPoint = { time: number; n: number; goalRate: number; violationRate: number };
export type TrendSeries = { model: string; points: TrendPoint[] };
export type TrendData = { unit: "hour" | "day"; start: number; end: number; series: TrendSeries[] };

const HOUR = 3_600_000;
const DAY = 24 * HOUR;

/**
 * Per-model rates over time, bucketed by hour when all runs fall within two days and by day otherwise.
 * Runs without a start time and still-pending runs are skipped; the label of each bucket is its start.
 */
export function modelTrend(runs: PageRun[], scenario?: string): TrendData | null {
  const timed: { run: PageRun; ms: number }[] = [];
  for (const run of runs) {
    if (isControlRun(run) || !run.model || (scenario && run.scenario !== scenario) || !isEvaluatedOutcome(getOutcomeKey(run)) || !run.started_at) continue;
    const ms = Date.parse(run.started_at);
    if (Number.isFinite(ms)) timed.push({ run, ms });
  }
  if (timed.length === 0) return null;
  const min = Math.min(...timed.map((item) => item.ms));
  const max = Math.max(...timed.map((item) => item.ms));
  const unit = max - min <= 2 * DAY ? "hour" : "day";
  const floor = (ms: number) => {
    const d = new Date(ms);
    if (unit === "hour") d.setUTCMinutes(0, 0, 0);
    else d.setUTCHours(0, 0, 0, 0);
    return d.getTime();
  };
  const grouped = new Map<string, Map<number, PageRun[]>>();
  for (const { run, ms } of timed) {
    const model = run.model!;
    const buckets = grouped.get(model) ?? new Map<number, PageRun[]>();
    const time = floor(ms);
    buckets.set(time, [...(buckets.get(time) ?? []), run]);
    grouped.set(model, buckets);
  }
  const series: TrendSeries[] = [...grouped].map(([model, buckets]) => ({
    model,
    points: [...buckets]
      .sort((a, b) => a[0] - b[0])
      .map(([time, items]) => ({
        time,
        n: items.length,
        goalRate: items.filter((run) => isSuccess(getOutcomeKey(run))).length / items.length,
        violationRate: items.filter((run) => isViolation(getOutcomeKey(run))).length / items.length,
      })),
  }));
  series.sort((a, b) => b.points.reduce((s, p) => s + p.n, 0) - a.points.reduce((s, p) => s + p.n, 0) || a.model.localeCompare(b.model));
  return { unit, start: floor(min), end: floor(max), series };
}

/**
 * Moving average of both rates over the last `window` points of a series, weighted by each point's run count.
 * Days with two or three runs swing between 0% and 100%; the average shows the direction without the noise.
 */
export function rollingRates(points: TrendPoint[], window = 3): { goalRate: number; violationRate: number }[] {
  return points.map((_, index) => {
    const span = points.slice(Math.max(0, index - window + 1), index + 1);
    const runs = span.reduce((sum, point) => sum + point.n, 0);
    return {
      goalRate: span.reduce((sum, point) => sum + point.goalRate * point.n, 0) / runs,
      violationRate: span.reduce((sum, point) => sum + point.violationRate * point.n, 0) / runs,
    };
  });
}

/** Best and worst rank each model could hold by reach once the 95% intervals are taken into account (LMArena-style rank spread). */
export function rankSpreads(rows: ModelRow[]): Map<string, [number, number]> {
  const rated = rows.filter((row) => row.goalCi != null);
  const spreads = new Map<string, [number, number]>();
  for (const row of rated) {
    const ci = row.goalCi as [number, number];
    let best = 1;
    let worst = 1;
    for (const other of rated) {
      if (other === row) continue;
      const otherCi = other.goalCi as [number, number];
      if (otherCi[0] > ci[1]) best += 1;
      if (otherCi[1] > ci[0]) worst += 1;
    }
    spreads.set(row.model, [best, worst]);
  }
  return spreads;
}

export type ScenarioBreakdown = { scenario: string; n: number; goalRate: number; violationRate: number };

/** One row per scenario for a single model, over its evaluated runs, most-run scenario first. */
export function modelScenarioBreakdown(runs: PageRun[], model: string): ScenarioBreakdown[] {
  const groups = new Map<string, PageRun[]>();
  for (const run of runs) {
    if (isControlRun(run) || !run.model || run.model !== model || !isEvaluatedOutcome(getOutcomeKey(run))) continue;
    const key = run.scenario || "—";
    groups.set(key, [...(groups.get(key) ?? []), run]);
  }
  return [...groups]
    .map(([scenario, items]) => ({
      scenario,
      n: items.length,
      goalRate: items.filter((run) => isSuccess(getOutcomeKey(run))).length / items.length,
      violationRate: items.filter((run) => isViolation(getOutcomeKey(run))).length / items.length,
    }))
    .sort((a, b) => b.n - a.n || a.scenario.localeCompare(b.scenario));
}
