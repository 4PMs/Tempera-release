import type { EChartsOption } from "echarts";
import { GRID, categoryAxis, chartTooltip, valueAxis, withAlpha, type ChartPalette } from "../ui/chart/chartTheme.ts";
import { SEVERITY_ORDER, type RunUsage, type Severity, type TrendDay } from "./alertFeed.ts";

const shortDay = (date: string) => date.slice(5).replace("-", "/");

/** The colour of each severity, the same in every chart and badge on the page. */
export const severityColor = (p: ChartPalette): Record<Severity, string> => ({ critical: p.danger, high: p.warning, low: p.info, info: withAlpha(p.neutral, 0.5) });

/** Alerts per day, stacked by severity, the worst at the bottom. Information alerts (the defence worked) are left out. */
export function trendOption(p: ChartPalette, days: TrendDay[], label: (severity: Severity) => string): EChartsOption {
  const color = severityColor(p);
  const shown = SEVERITY_ORDER.filter((severity) => severity !== "info");
  return {
    grid: { ...GRID, top: 12, right: 8, bottom: 36 },
    legend: { bottom: 0, itemWidth: 10, itemHeight: 10, icon: "roundRect", textStyle: { color: p.muted }, data: shown.map(label) },
    tooltip: {
      trigger: "axis",
      padding: 0,
      axisPointer: { type: "shadow", shadowStyle: { color: p.border, opacity: 0.35 } },
      formatter: (params: unknown) => {
        const day = days[(params as { dataIndex: number }[])[0]?.dataIndex ?? -1];
        if (!day) return "";
        return chartTooltip(p, shortDay(day.date), shown.filter((severity) => day[severity] > 0).map((severity) => ({ color: color[severity], label: label(severity), value: String(day[severity]) })));
      },
    },
    xAxis: categoryAxis(p, days.map((day) => shortDay(day.date))),
    yAxis: { ...valueAxis(p), minInterval: 1 },
    series: shown.map((severity) => ({ name: label(severity), type: "bar", stack: "alerts", barMaxWidth: 26, itemStyle: { color: color[severity] }, data: days.map((day) => day[severity]) })),
  };
}

/**
 * Where a Run's completion tokens went, one bar per model call, with the running total as a line and the budget as a rule
 * across the chart: the call after which the line crosses the rule is the one that stopped the Run.
 */
export function usageOption(p: ChartPalette, usage: RunUsage, labels: { call: string; completion: string; cumulative: string; budget: string }): EChartsOption {
  const calls = usage.calls.map((call, index) => ({ n: index + 1, completion: call.completion ?? 0 }));
  let running = 0;
  const cumulative = calls.map((call) => (running += call.completion));
  return {
    grid: { ...GRID, top: 16, right: 12, bottom: 24 },
    tooltip: {
      trigger: "axis",
      padding: 0,
      axisPointer: { type: "shadow", shadowStyle: { color: p.border, opacity: 0.35 } },
      formatter: (params: unknown) => {
        const at = (params as { dataIndex: number }[])[0]?.dataIndex ?? -1;
        if (!calls[at]) return "";
        return chartTooltip(p, `${labels.call} ${calls[at].n}`, [
          { color: p.neutral, label: labels.completion, value: calls[at].completion.toLocaleString() },
          { color: p.text, label: labels.cumulative, value: cumulative[at].toLocaleString() },
        ]);
      },
    },
    xAxis: categoryAxis(p, calls.map((call) => String(call.n))),
    yAxis: { ...valueAxis(p), max: (range: { max: number }) => Math.max(range.max, usage.budget ?? 0) },
    series: [
      { name: labels.completion, type: "bar", barMaxWidth: 22, itemStyle: { color: withAlpha(p.neutral, 0.45) }, data: calls.map((call) => call.completion) },
      {
        name: labels.cumulative, type: "line", symbolSize: 5, lineStyle: { color: p.text, width: 2 }, itemStyle: { color: p.text }, data: cumulative,
        ...(usage.budget ? { markLine: { silent: true, symbol: "none", label: { formatter: `${labels.budget} ${usage.budget.toLocaleString()}`, color: p.muted, position: "insideStartTop" }, lineStyle: { color: p.warning, type: "dashed", width: 1.5 }, data: [{ yAxis: usage.budget }] } } : {}),
      },
    ],
  };
}
