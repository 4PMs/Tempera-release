import type { EChartsOption } from "echarts";
import type { Tone } from "../ui/badge.tsx";
import { withAlpha, type ChartPalette } from "../ui/chart/chartTheme.ts";
import type { ScoreBand } from "./findingsFeed.ts";

/**
 * The CVSS bands in the console's severity colours, the same scale the alerts use (critical red, high orange, then blue, then grey), so a
 * severity reads the same wherever it is shown. The rank decides the colour, not the name: medium takes the blue the alerts give "low".
 */
export const BAND_TONE: Record<ScoreBand, Tone> = { critical: "danger", high: "warning", medium: "info", low: "neutral" };
export const bandColor = (p: ChartPalette): Record<ScoreBand, string> => ({ critical: p.danger, high: p.warning, medium: p.info, low: withAlpha(p.neutral, 0.5) });

/** The CVSS v3.1 rating of a score. */
export const bandOfScore = (score: number): ScoreBand => (score >= 9 ? "critical" : score >= 7 ? "high" : score >= 4 ? "medium" : "low");

/** A bar per band, each in its own colour, nothing else drawn: the counts are written under it. */
export function bandOption(p: ChartPalette, counts: { band: ScoreBand; value: number }[]): EChartsOption {
  const color = bandColor(p);
  return {
    grid: { left: 0, right: 0, top: 2, bottom: 0 },
    tooltip: { show: false },
    xAxis: { type: "category", data: counts.map((item) => item.band), show: false },
    yAxis: { type: "value", show: false, min: 0 },
    series: [{ type: "bar", barWidth: "62%", silent: true, data: counts.map((item) => ({ value: item.value, itemStyle: { color: color[item.band], borderRadius: [3, 3, 0, 0] } })), showBackground: true, backgroundStyle: { color: withAlpha(p.neutral, 0.08), borderRadius: [3, 3, 0, 0] } }],
  };
}
