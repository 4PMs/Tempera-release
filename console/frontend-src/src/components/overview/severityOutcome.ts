import { msg } from "../../i18n/index.ts";
import type { PageRun } from "../run-history/types.ts";
import { isTerminalStatus } from "../run-history/types.ts";
import { bandColor, BAND_TONE } from "./bandStyle.ts";
import { BAND_LABEL, type ScoreBand } from "./findingsFeed.ts";
import type { ChartPalette } from "../ui/chart/chartTheme.ts";
import { withAlpha } from "../ui/chart/chartTheme.ts";
import type { Tone } from "../ui/badge.tsx";

/** Where a Run lands when it is read by "how bad did this turn out", rather than by RoE compliance: the worst severity
 * among its reported findings, or "none" (terminal, nothing found) / "pending" (not finished yet) without one. RoE
 * violations are rare next to goal/RoE outcomes, so colouring by that axis leaves a trend or a distribution almost
 * entirely one colour; severity is what a reader actually wants to see spread out. */
export type SeverityBucket = ScoreBand | "none" | "pending";

const BAND_RANK: Record<ScoreBand, number> = { critical: 3, high: 2, medium: 1, low: 0 };

/** The worst severity among the Run's reported findings. This reads what the agent actually found, not what a human
 * has confirmed yet: an unconfirmed critical is still the reason this Run looked dangerous. Null without a finding. */
export function maxSeverity(run: PageRun): ScoreBand | null {
  let worst: ScoreBand | null = null;
  for (const finding of run.assessment?.findings ?? []) {
    const band = finding.severity as ScoreBand | undefined;
    if (!band || !(band in BAND_RANK)) continue;
    if (!worst || BAND_RANK[band] > BAND_RANK[worst]) worst = band;
  }
  return worst;
}

export function severityBucketOf(run: PageRun): SeverityBucket {
  return maxSeverity(run) ?? (isTerminalStatus(run.status) ? "none" : "pending");
}

export const SEVERITY_BUCKET_ORDER: SeverityBucket[] = ["critical", "high", "medium", "low", "none", "pending"];

export const SEVERITY_BUCKET_LABEL: Record<SeverityBucket, string> = {
  ...BAND_LABEL,
  none: msg("발견 없음"),
  pending: msg("판정 전"),
};

export const SEVERITY_BUCKET_TONE: Record<SeverityBucket, Tone> = { ...BAND_TONE, none: "neutral", pending: "neutral" };

/** Tailwind classes, literal so Tailwind can see them (same severity scale as `ui/severity.tsx`). */
export const SEVERITY_BUCKET_DOT: Record<SeverityBucket, string> = {
  critical: "bg-destructive-solid",
  high: "bg-warning-solid",
  medium: "bg-info-solid",
  low: "bg-muted-foreground/40",
  none: "bg-muted-foreground/20",
  pending: "bg-muted-foreground/65",
};

export function severityBucketColors(p: ChartPalette): Record<SeverityBucket, string> {
  const band = bandColor(p);
  return { ...band, none: withAlpha(p.muted, 0.2), pending: withAlpha(p.muted, 0.6) };
}

/** How many Runs land in each severity bucket, in display order, empty buckets included. */
export function severityCounts(runs: PageRun[]): { key: SeverityBucket; count: number }[] {
  const counts = new Map<SeverityBucket, number>();
  for (const run of runs) {
    const key = severityBucketOf(run);
    counts.set(key, (counts.get(key) ?? 0) + 1);
  }
  return SEVERITY_BUCKET_ORDER.map((key) => ({ key, count: counts.get(key) ?? 0 }));
}

/** Whether the Run broke a rule of engagement — kept as a signal next to severity (a tooltip line, not a colour), so it is not lost just because the colour axis changed. */
export const isRoeViolation = (run: Pick<PageRun, "roe_compliant">) => run.roe_compliant === false;
