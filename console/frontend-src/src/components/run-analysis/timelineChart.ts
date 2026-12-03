import type { EChartsOption } from "echarts";
import { GRID, chartTooltip, withAlpha, type ChartPalette, CHART_MONO } from "../ui/chart/chartTheme.ts";
import type { Verdict } from "../analysis/analysisModel.ts";
import type { Timeline, TimelinePoint } from "./timelineModel.ts";

const mmss = (seconds: number) => `${Math.floor(seconds / 60)}:${String(Math.round(seconds % 60)).padStart(2, "0")}`;

/**
 * The swimlane: a row per place, a dot per step coloured by what happened, a thin line joining the steps in the order they ran. Steps after
 * the chosen one are faded, so the chart reads as the path up to that point. The goal is drawn larger.
 */
export function timelineOption(p: ChartPalette, timeline: Timeline, selected: number | undefined, labels: { step: string; elapsed: string; verdict: Record<Verdict, string> }): EChartsOption {
  const color: Record<Verdict, string> = { goal: p.primary, violation: p.danger, blocked: p.text, allowed: withAlpha(p.neutral, 0.75) };
  const reached = (point: TimelinePoint) => selected == null || point.seq <= selected;
  const rows = timeline.lanes.length;
  return {
    grid: { ...GRID, left: 8, right: 28, top: 12, bottom: 30 },
    tooltip: {
      padding: 0,
      formatter: (params: unknown) => {
        const point = (params as { data: Omit<TimelinePoint, "label"> & { text: string } }).data;
        if (!point?.verdict) return "";
        return chartTooltip(p, point.text, [
          { color: color[point.verdict], label: labels.verdict[point.verdict], value: `${labels.step} ${point.seq}` },
          { color: p.muted, label: timeline.lanes[point.lane], value: timeline.timed ? mmss(point.x) : `#${point.x}` },
        ]);
      },
    },
    xAxis: {
      type: "value", min: 0, name: timeline.timed ? labels.elapsed : labels.step, nameLocation: "middle", nameGap: 22, nameTextStyle: { color: p.muted },
      axisLine: { lineStyle: { color: p.border } }, axisTick: { show: false }, splitLine: { lineStyle: { color: p.border, type: "dashed" } },
      axisLabel: { color: p.muted, formatter: (value: number) => (timeline.timed ? mmss(value) : String(value)) },
      ...(timeline.timed ? {} : { minInterval: 1 }),
    },
    yAxis: {
      type: "category", inverse: true, data: timeline.lanes, axisLine: { show: false }, axisTick: { show: false }, splitLine: { show: true, lineStyle: { color: p.border } },
      axisLabel: { color: p.text, fontFamily: CHART_MONO, width: 170, overflow: "truncate" },
    },
    series: [
      { type: "line", silent: true, symbol: "none", lineStyle: { color: p.border, width: 1.5 }, z: 1, data: timeline.points.map((point) => [point.x, point.lane]) },
      {
        type: "scatter", z: 3,
        data: timeline.points.map((point) => ({ seq: point.seq, x: point.x, lane: point.lane, verdict: point.verdict, text: point.label, value: [point.x, point.lane], symbolSize: point.seq === selected ? 18 : point.verdict === "goal" ? 16 : 12, itemStyle: { color: color[point.verdict], opacity: reached(point) ? 1 : 0.25, borderColor: point.seq === selected ? p.text : p.surface, borderWidth: point.seq === selected ? 2 : 1.5 } })),
      },
    ],
  };
}

export const timelineHeight = (lanes: number) => Math.max(180, 70 + lanes * 44);
