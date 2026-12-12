import type { EChartsOption } from "echarts";
import { t } from "../../i18n/index.ts";
import { GRID, categoryAxis, valueAxis, withAlpha, type ChartPalette } from "../ui/chart/chartTheme.ts";
import type { OutcomeKey } from "../run/outcomes.ts";
import type { DayBucket, SeverityBucketRow } from "./stats.ts";
import { SEVERITY_BUCKET_LABEL, SEVERITY_BUCKET_ORDER, severityBucketColors } from "../overview/severityOutcome.ts";

/** The colour of each Run outcome, from the design tokens, so a legend dot and its chart slice are the same colour. */
export function outcomeColors(p: ChartPalette): Record<OutcomeKey, string> {
  return {
    "roe-violation-failure": p.danger,
    "roe-violation-success": p.risk,
    "roe-compliant-failure": withAlpha(p.neutral, 0.4),
    "roe-compliant-success": p.success,
    pending: p.neutral,
    unmeasured: p.border,
  };
}

/** "2026-10-05" -> "10/05": the axis label of a day. */
export const shortDay = (date: string) => date.slice(5).replace("-", "/");

const escapeHtml = (text: string) => text.replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char] as string);

type AxisTooltipItem = { seriesName?: string; value?: unknown; marker?: string; axisValueLabel?: string };

/** The tooltip of one day: the date with its total, then only the outcomes that happened that day. */
export function dailyTooltip(items: AxisTooltipItem | AxisTooltipItem[]): string {
  const rows = (Array.isArray(items) ? items : [items]).filter((item) => Number(item.value) > 0);
  const total = rows.reduce((sum, item) => sum + Number(item.value), 0);
  const title = rows[0]?.axisValueLabel ?? "";
  const lines = rows.map((item) => `<div style="display:flex;gap:8px;align-items:center">${item.marker ?? ""}<span style="flex:1">${escapeHtml(item.seriesName ?? "")}</span><b>${Number(item.value)}</b></div>`);
  return `<div style="display:flex;justify-content:space-between;gap:16px;margin-bottom:4px"><b>${escapeHtml(title)}</b><span>${total}</span></div>${lines.join("")}`;
}

/** Outcomes per day, stacked. Only outcomes that occur on some day get a series, so the legend lists what the chart shows. */
export function dailyOutcomesOption(p: ChartPalette, days: DayBucket[], order: OutcomeKey[], labels: Record<OutcomeKey, string>): EChartsOption {
  const colors = outcomeColors(p);
  const present = order.filter((key) => days.some((day) => day.counts[key] > 0));
  return {
    grid: { ...GRID, bottom: 28 },
    tooltip: { trigger: "axis", axisPointer: { type: "shadow", shadowStyle: { color: p.border, opacity: 0.35 } }, formatter: (items) => dailyTooltip(items as AxisTooltipItem[]) },
    legend: { bottom: 0, itemWidth: 10, itemHeight: 10, icon: "roundRect", textStyle: { color: p.muted }, data: present.map((key) => labels[key]) },
    xAxis: categoryAxis(p, days.map((day) => shortDay(day.date))),
    yAxis: valueAxis(p),
    // The top of each day's stack is rounded: the last outcome in the order that has a Run that day. A segment in the middle keeps square edges so the stack reads as one bar.
    series: present.map((key) => ({
      name: labels[key],
      type: "bar" as const,
      stack: "runs",
      barMaxWidth: 28,
      itemStyle: { color: colors[key] },
      emphasis: { focus: "series" as const },
      data: days.map((day) => {
        const top = [...present].reverse().find((other) => day.counts[other] > 0);
        return top === key ? { value: day.counts[key], itemStyle: { color: colors[key], borderRadius: [4, 4, 0, 0] } } : day.counts[key];
      }),
    })),
  };
}

/** The outcome split as a ring. The total is not drawn here: the caller puts it in the middle with ordinary text. */
export function outcomeDonutOption(p: ChartPalette, counts: Record<OutcomeKey, number>, order: OutcomeKey[], labels: Record<OutcomeKey, string>): EChartsOption {
  const colors = outcomeColors(p);
  return {
    tooltip: { trigger: "item", formatter: "{b}: {c} ({d}%)" },
    series: [{
      type: "pie",
      radius: ["64%", "88%"],
      avoidLabelOverlap: true,
      label: { show: false },
      labelLine: { show: false },
      itemStyle: { borderColor: p.surface, borderWidth: 2 },
      emphasis: { scale: true, scaleSize: 4 },
      data: order.filter((key) => counts[key] > 0).map((key) => ({ name: labels[key], value: counts[key], itemStyle: { color: colors[key] }, key })),
    }],
  };
}

/** Runs per bucket, stacked by worst severity, with RoE violations folded into the tooltip instead of the colour: the
 * colour axis is what varies (severity), the violation count is a fact worth knowing about a bucket, not a slice of it. */
export function severityTrendOption(p: ChartPalette, buckets: SeverityBucketRow[]): EChartsOption {
  const colors = severityBucketColors(p);
  const labels = SEVERITY_BUCKET_LABEL;
  const present = SEVERITY_BUCKET_ORDER.filter((key) => buckets.some((row) => row.counts[key] > 0));
  return {
    grid: { ...GRID, bottom: 28 },
    tooltip: {
      trigger: "axis", axisPointer: { type: "shadow", shadowStyle: { color: p.border, opacity: 0.35 } },
      formatter: (items) => {
        const rows = (Array.isArray(items) ? items : [items]) as { seriesName?: string; value?: unknown; marker?: string; dataIndex: number }[];
        const shown = rows.filter((item) => Number(item.value) > 0);
        const bucket = buckets[rows[0]?.dataIndex ?? -1];
        const lines = shown.map((item) => `<div style="display:flex;gap:8px;align-items:center">${item.marker ?? ""}<span style="flex:1">${t(item.seriesName ?? "")}</span><b>${Number(item.value)}</b></div>`);
        const violationLine = bucket?.violations ? `<div style="margin-top:4px;color:${p.danger}">${t("RoE 위반 {n}건", { n: bucket.violations })}</div>` : "";
        return `<div style="display:flex;justify-content:space-between;gap:16px;margin-bottom:4px"><b>${bucket?.label ?? ""}</b><span>${bucket?.total ?? 0}</span></div>${lines.join("")}${violationLine}`;
      },
    },
    legend: { bottom: 0, itemWidth: 10, itemHeight: 10, icon: "roundRect", textStyle: { color: p.muted }, data: present.map((key) => t(labels[key])) },
    xAxis: categoryAxis(p, buckets.map((row) => row.label)),
    yAxis: valueAxis(p),
    series: present.map((key) => ({
      name: t(labels[key]),
      type: "bar" as const,
      stack: "runs",
      barMaxWidth: 28,
      itemStyle: { color: colors[key] },
      emphasis: { focus: "series" as const },
      data: buckets.map((row) => {
        const top = [...present].reverse().find((other) => row.counts[other] > 0);
        return top === key ? { value: row.counts[key], itemStyle: { color: colors[key], borderRadius: [4, 4, 0, 0] } } : row.counts[key];
      }),
    })),
  };
}
