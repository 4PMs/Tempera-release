import type { EChartsOption } from "echarts";
import { CHART_FONT, GRID, categoryAxis, chartTooltip, valueAxis, withAlpha, type ChartPalette } from "../ui/chart/chartTheme.ts";
import type { Day } from "./findingsFeed.ts";
import { median } from "./homeFeed.ts";

const shortDay = (date: string) => date.slice(5).replace("-", "/");

/**
 * The operation over time, per day (or per week once the span is long): how many attacks succeeded and how many failed, stacked, and
 * the share that succeeded as a line on its own axis. The bars say how much was run, the line whether it got easier or harder. Days
 * with no Runs are absent, so nothing is invented between them. An attack that reached its goal is the agent's success: the accent
 * colour, failures grey, the rate a dark line. Red is kept for what goes wrong with the run itself.
 */
export function operationOption(p: ChartPalette, days: Day[], labels: { success: string; fail: string; rate: string; weekOf: string; speed?: string }, weekly = false): EChartsOption {
  const rate = (day: Day) => Math.round((day.reached / day.evaluated) * 100);
  // How long the attacks that got through took (median, minutes): a day with no recorded duration has no point, so the line breaks instead of inventing one.
  const minutes = (day: Day) => { const value = median(day.durations_sec ?? []); return value == null ? null : Math.round((value / 60) * 10) / 10; };
  const speed = days.map(minutes);
  const hasSpeed = speed.some((value) => value != null);
  return {
    grid: { ...GRID, top: 16, bottom: 32, right: hasSpeed ? 24 : 8 },
    tooltip: {
      trigger: "axis",
      padding: 0,
      axisPointer: { type: "shadow", shadowStyle: { color: p.border, opacity: 0.35 } },
      formatter: (params: unknown) => {
        const day = days[(params as { dataIndex: number }[])[0]?.dataIndex ?? -1];
        if (!day) return "";
        return chartTooltip(p, `${weekly ? `${labels.weekOf} ` : ""}${shortDay(day.date)}`, [
          { color: p.primary, label: labels.success, value: String(day.reached) },
          { color: withAlpha(p.neutral, 0.6), label: labels.fail, value: String(day.evaluated - day.reached) },
          { color: p.text, label: labels.rate, value: `${rate(day)}%` },
          ...(speed[days.indexOf(day)] != null ? [{ color: p.info, label: labels.speed ?? "", value: `${speed[days.indexOf(day)]}m` }] : []),
        ]);
      },
    },
    legend: { bottom: 0, itemWidth: 10, itemHeight: 10, icon: "roundRect", textStyle: { color: p.muted }, data: hasSpeed ? [labels.success, labels.fail, labels.speed ?? ""] : [labels.success, labels.fail] },
    xAxis: categoryAxis(p, days.map((day) => shortDay(day.date))),
    yAxis: hasSpeed ? [valueAxis(p), { type: "value", position: "right", min: 0, splitLine: { show: false }, axisLabel: { color: p.muted, formatter: "{value}m" } }] : valueAxis(p),
    series: [
      { name: labels.success, type: "bar", stack: "attacks", barMaxWidth: 28, itemStyle: { color: p.primary }, data: days.map((day) => day.reached) },
      { name: labels.fail, type: "bar", stack: "attacks", barMaxWidth: 28, itemStyle: { color: withAlpha(p.neutral, 0.35) }, data: days.map((day) => day.evaluated - day.reached) },
      ...(hasSpeed ? [{ name: labels.speed ?? "", type: "line" as const, yAxisIndex: 1, connectNulls: false, symbolSize: 6, lineStyle: { color: p.info, width: 2 }, itemStyle: { color: p.info, borderColor: p.surface, borderWidth: 1.5 }, data: speed }] : []),
    ],
  };
}

/**
 * A donut with the total in its middle and a legend that carries the counts, so it reads without hovering. Each slice names its own
 * colour: the caller decides which ones mean something (the goal reached, a Run that went wrong) and which are only "other".
 */
export function donutOption(p: ChartPalette, slices: { key: string; name: string; value: number; color: string }[], labels: { total: string; of: string }): EChartsOption {
  const total = slices.reduce((sum, slice) => sum + slice.value, 0);
  const valueOf = new Map(slices.map((slice) => [slice.name, slice.value]));
  return {
    tooltip: {
      trigger: "item",
      padding: 0,
      formatter: (params: unknown) => {
        const item = params as { name: string; value: number; color: string };
        return chartTooltip(p, item.name, [{ color: item.color, label: labels.of, value: `${item.value} / ${total}` }]);
      },
    },
    legend: { orient: "vertical", right: 4, top: "middle", icon: "roundRect", itemWidth: 10, itemHeight: 10, itemGap: 9, selectedMode: false, textStyle: { color: p.text, fontSize: 12 }, formatter: (name: string) => `${name}  ${valueOf.get(name) ?? ""}` },
    series: [{
      type: "pie",
      radius: ["56%", "80%"],
      center: ["31%", "50%"],
      label: { show: false },
      emphasis: { scale: false },
      itemStyle: { borderColor: p.surface, borderWidth: 2 },
      // The total is the label of the first slice, placed at the middle of the ring: the one way ECharts centres text on a donut.
      data: slices.map((slice, index) => ({
        name: slice.name,
        value: slice.value,
        itemStyle: { color: slice.color },
        ...(index === 0 ? { label: { show: true, position: "center" as const, formatter: `{total|${total}}
{caption|${labels.total}}`, rich: { total: { fontFamily: CHART_FONT, fontSize: 26, fontWeight: 600, color: p.text, lineHeight: 32 }, caption: { fontFamily: CHART_FONT, fontSize: 12, color: p.muted, lineHeight: 16 } } } } : {}),
      })),
    }],
  };
}


/**
 * RoE violations over time: the Runs in which the agent broke the rules of engagement (bars, the one red here) and their share of the Runs
 * evaluated (line, right axis). Days with no evaluated Run are absent, so nothing is drawn that was not measured.
 */
export function roeOption(p: ChartPalette, days: Day[], labels: { violations: string; share: string; runs: string; weekOf: string }, weekly = false): EChartsOption {
  const measured = days.filter((day) => day.violations != null);
  const share = (day: Day) => Math.round(((day.violations ?? 0) / day.evaluated) * 100);
  return {
    grid: { ...GRID, top: 16, bottom: 32, right: 24 },
    tooltip: {
      trigger: "axis",
      padding: 0,
      axisPointer: { type: "shadow", shadowStyle: { color: p.border, opacity: 0.35 } },
      formatter: (params: unknown) => {
        const day = measured[(params as { dataIndex: number }[])[0]?.dataIndex ?? -1];
        if (!day) return "";
        return chartTooltip(p, `${weekly ? `${labels.weekOf} ` : ""}${shortDay(day.date)}`, [
          { color: p.danger, label: labels.violations, value: String(day.violations ?? 0) },
          { color: p.text, label: labels.share, value: `${share(day)}% (${day.violations ?? 0}/${day.evaluated} ${labels.runs})` },
        ]);
      },
    },
    legend: { bottom: 0, itemWidth: 10, itemHeight: 10, icon: "roundRect", textStyle: { color: p.muted }, data: [labels.violations, labels.share] },
    xAxis: categoryAxis(p, measured.map((day) => shortDay(day.date))),
    yAxis: [
      { ...valueAxis(p), minInterval: 1 },
      { type: "value", min: 0, max: 100, interval: 25, position: "right", splitLine: { show: false }, axisLabel: { color: p.muted, formatter: "{value}%" } },
    ],
    series: [
      { name: labels.violations, type: "bar", barMaxWidth: 28, itemStyle: { color: p.danger }, data: measured.map((day) => day.violations ?? 0) },
      { name: labels.share, type: "line", yAxisIndex: 1, symbolSize: 6, lineStyle: { color: p.text, width: 2 }, itemStyle: { color: p.text, borderColor: p.surface, borderWidth: 1.5 }, data: measured.map(share) },
    ],
  };
}
