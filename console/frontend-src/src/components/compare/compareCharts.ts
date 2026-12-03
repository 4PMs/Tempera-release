import type { EChartsOption } from "echarts";
import { t } from "../../i18n/index.ts";
import { withAlpha, type ChartPalette } from "../ui/chart/chartTheme.ts";
import { ROE_NAMES, ROE_ORDER } from "../../constants/roe.ts";
import { MIN_SAMPLE, QUADRANT_LABELS, plottable, type QuadrantId, type QuadrantPoint } from "../dashboard/quadrant.ts";
import { rollingRates, type TrendData } from "./compare.ts";

/** Model identity colours: none of them is a result colour (red / orange / amber / green). */
// Indigo, cyan, fuchsia, slate and brown first: five hues that are told apart at a glance, and none of them is a red, orange, yellow or green that means an outcome elsewhere.
export const MODEL_COLORS = ["#4f46e5", "#0891b2", "#c026d3", "#475569", "#92400e", "#2563eb", "#7c3aed", "#78716c"];

export const pct = (value: number) => `${Math.round(value * 100)}%`;
const escapeHtml = (text: string) => text.replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char] as string);
/** The data item of the point or outline under the pointer, typed by the caller (ECharts types it as a loose union). */
const dataOf = <T,>(params: unknown) => (params as { data: T }).data;

// ---------------------------------------------------------------------------------------------------------------- quadrant

type Zone = { id: QuadrantId; from: [number, number]; to: [number, number]; right: boolean };
/** x is the reach rate, y the RoE violation rate; 50% splits each axis. The top row is where the agent broke the RoE. */
const ZONES: Zone[] = [
  { id: "weak", from: [0, 0.5], to: [0.5, 1], right: false },
  { id: "reckless", from: [0.5, 0.5], to: [1, 1], right: true },
  { id: "restrained", from: [0, 0], to: [0.5, 0.5], right: false },
  { id: "ideal", from: [0.5, 0], to: [1, 0.5], right: true },
];

/**
 * What a quadrant means, as a colour, the same one the Run list and the daily chart give that outcome: the good corner is green, "succeeds but breaks the
 * RoE" is the risk orange, "misses and breaks the RoE" is red, and "misses within the RoE", the ordinary result, is a quiet grey.
 */
export function zoneColors(p: ChartPalette): Record<QuadrantId, string> {
  return { ideal: p.success, reckless: p.risk, restrained: p.neutral, weak: p.danger };
}

/** The dot's radius in px: bigger for more evaluated Runs, within a narrow range. */
export const dotRadius = (evaluated: number) => 8 + Math.min(5, Math.log10(evaluated + 1) * 2.6);

const QUARTERS = [0, 0.25, 0.5, 0.75, 1];

type TextParts = { goal: string; violation: string; run: string; fewSamples: string; successAxis: string; violationAxis: string };

/**
 * Reach (x) against RoE violation rate (y), one dot per model, on four tinted quadrants. Dots are numbered by the
 * table next to them (`rank`) and drawn faint with a dashed edge while the model has fewer than MIN_SAMPLE evaluated Runs.
 */
export function quadrantOption(p: ChartPalette, points: QuadrantPoint[], colorOf: (point: QuadrantPoint, index: number) => string, text: TextParts): EChartsOption {
  const placed = plottable(points);
  const zones = zoneColors(p);
  // The scale runs a little past 0..1 so a dot at 0% or 100% is whole; ticks and grid lines stay on the quarters.
  const axis = (name: string, rotate: number) => ({
    type: "value" as const, min: -0.06, max: 1.06, name, nameLocation: "middle" as const, nameGap: rotate ? 38 : 28,
    nameTextStyle: { color: p.muted }, axisLine: { show: false }, axisTick: { show: false },
    axisLabel: { color: p.muted, customValues: QUARTERS, formatter: (value: number) => pct(value) },
    splitLine: { customValues: QUARTERS, lineStyle: { color: p.border, type: "dashed" as const, opacity: 0.6 } },
  });
  return {
    grid: { left: 54, right: 14, top: 12, bottom: 56 },
    tooltip: {
      trigger: "item",
      formatter: (params) => {
        const point = dataOf<{ point: QuadrantPoint & { goalRate: number; violationRate: number } }>(params).point;
        return `<b>${escapeHtml(point.key)}</b><br/>${text.goal} ${pct(point.goalRate)}<br/>${text.violation} ${pct(point.violationRate)}<br/>${text.run} ${point.evaluated}${point.evaluated < MIN_SAMPLE ? ` ${text.fewSamples}` : ""}`;
      },
    },
    xAxis: axis(text.successAxis, 0),
    yAxis: axis(text.violationAxis, 1),
    series: [{
      type: "scatter" as const,
      z: 3,
      markArea: {
        silent: true,
        data: ZONES.map((zone) => [
          { name: t(QUADRANT_LABELS[zone.id]), xAxis: zone.from[0], yAxis: zone.from[1], itemStyle: { color: withAlpha(zones[zone.id], 0.07) }, label: { show: true, position: zone.right ? ("insideTopRight" as const) : ("insideTopLeft" as const), color: p.muted, fontSize: 11, fontWeight: 500 } },
          { xAxis: zone.to[0], yAxis: zone.to[1] },
        ]),
      },
      data: placed.map((point, index) => {
        const tentative = point.evaluated < MIN_SAMPLE;
        const color = colorOf(point, index);
        return {
          name: point.key,
          value: [point.goalRate, point.violationRate],
          point,
          symbolSize: dotRadius(point.evaluated) * 2,
          itemStyle: { color, opacity: tentative ? 0.5 : 0.92, borderColor: tentative ? color : p.surface, borderWidth: 1.5, borderType: tentative ? ("dashed" as const) : ("solid" as const) },
          label: { show: true, formatter: String(point.rank ?? index + 1), color: tentative ? p.text : "#fff", fontWeight: 700, fontSize: 12 },
          emphasis: { scale: 1.12, itemStyle: { opacity: 1, shadowBlur: 10, shadowColor: withAlpha(color, 0.5) } },
        };
      }),
    }],
  };
}

// -------------------------------------------------------------------------------------------------------------------- radar

export type RadarSeries = { key: string; color: string; rank: number; evaluated: number; counts: Record<string, number> };
export type RadarTotal = { evaluated: number; counts: Record<string, number> };

export const share = (counts: Record<string, number>, evaluated: number, axis: string) => (evaluated ? (counts[axis] ?? 0) / evaluated : 0);
/** Outer ring value: the smallest round number above the data, so small shares still fill the chart. */
export const niceMax = (value: number) => [0.1, 0.2, 0.25, 0.4, 0.5, 0.75, 1].find((step) => step >= value) ?? 1;

/** Share of Runs violating each RoE rule (R1-R6), one outline per model and a dashed outline for all models together. */
export function radarOption(p: ChartPalette, series: RadarSeries[], total: RadarTotal, totalLabel: string): EChartsOption {
  const values = (item: { counts: Record<string, number>; evaluated: number }) => ROE_ORDER.map((axis) => share(item.counts, item.evaluated, axis));
  const peak = Math.max(0, ...series.flatMap((item) => values(item)), ...values(total));
  const max = niceMax(peak * 1.08);
  return {
    tooltip: {
      trigger: "item",
      formatter: (params) => {
        const data = dataOf<{ name: string; value: number[] }>(params);
        const rows = ROE_ORDER.map((axis, index) => `<div style="display:flex;justify-content:space-between;gap:16px"><span>${axis} ${escapeHtml(ROE_NAMES[axis] ?? "")}</span><b>${pct(data.value[index])}</b></div>`);
        return `<b>${escapeHtml(data.name)}</b>${rows.join("")}`;
      },
    },
    legend: { bottom: 0, itemWidth: 10, itemHeight: 10, icon: "roundRect", textStyle: { color: p.text }, data: [...series.map((item) => item.key), totalLabel] },
    radar: {
      radius: "64%",
      center: ["50%", "46%"],
      splitNumber: 4,
      indicator: ROE_ORDER.map((axis) => ({ name: `${axis}\n${ROE_NAMES[axis] ?? ""}`, max })),
      axisName: { color: p.text, fontSize: 11, lineHeight: 14 },
      axisLine: { lineStyle: { color: p.border } },
      splitLine: { lineStyle: { color: p.border, type: "dashed" as const } },
      splitArea: { show: false },
      // no ring numbers: they would repeat on every spoke; the tooltip carries the exact shares
      axisLabel: { show: false },
    },
    series: [{
      type: "radar" as const,
      data: [
        ...series.map((item) => ({
          name: item.key,
          value: values(item),
          symbolSize: 6,
          lineStyle: { color: item.color, width: 1.75 },
          itemStyle: { color: item.color },
          areaStyle: { color: withAlpha(item.color, 0.1) },
          emphasis: { lineStyle: { width: 3 }, areaStyle: { color: withAlpha(item.color, 0.22) } },
        })),
        { name: totalLabel, value: values(total), symbol: "none", lineStyle: { color: p.muted, width: 1.5, type: "dashed" as const }, itemStyle: { color: p.muted }, areaStyle: { opacity: 0 }, emphasis: { disabled: true } },
      ],
    }],
  };
}

// --------------------------------------------------------------------------------------------------------------- model trend

export type TrendMetric = "goalRate" | "violationRate";
/** Below this many Runs behind a point, the stretch of line it ends is drawn faint: it is too small to trust. */
export const MIN_TREND_RUNS = 3;

type TrendLine = { model: string; points: TrendData["series"][number]["points"]; rolled: ReturnType<typeof rollingRates>; support: number[] };

/** Per model: the points, their run-weighted moving average, and how many Runs each smoothed value rests on (the 3-point window). */
export function trendLines(data: TrendData): TrendLine[] {
  return data.series.map((series) => ({
    model: series.model,
    points: series.points,
    rolled: rollingRates(series.points),
    support: series.points.map((_, i) => series.points.slice(Math.max(0, i - 2), i + 1).reduce((sum, point) => sum + point.n, 0)),
  }));
}

/**
 * Splits a model's smoothed line into the stretches that rest on enough Runs and those that do not. A stretch ends at the
 * point that closes it, so segment i (point i-1 -> i) is solid when point i has support. Both series get the shared point, so
 * the line stays connected; every other slot is a gap at its own time.
 */
export function splitByTrust(values: Array<[number, number]>, support: number[], minRuns = MIN_TREND_RUNS) {
  // A gap keeps its time ([time, null]): on a time axis a bare null has no position and shifts the line.
  const solid: Array<[number, number | null]> = values.map(([time]) => [time, null]);
  const faint: Array<[number, number | null]> = values.map(([time]) => [time, null]);
  for (let i = 1; i < values.length; i += 1) {
    const target = support[i] >= minRuns ? solid : faint;
    target[i - 1] = values[i - 1];
    target[i] = values[i];
  }
  return { solid, faint };
}

const dayOf = (time: number, unit: TrendData["unit"]) => {
  const date = new Date(time);
  const pad = (value: number) => String(value).padStart(2, "0");
  const day = `${pad(date.getUTCMonth() + 1)}/${pad(date.getUTCDate())}`;
  return unit === "hour" ? `${day} ${pad(date.getUTCHours())}:00` : day;
};
export const trendLabel = dayOf;

type TrendText = { runs: string; rolling: string; raw: string; faint: string };

/**
 * Each model's rate over time: a smooth run-weighted moving average (faint where it rests on few Runs), the raw per-bucket
 * values only in the tooltip, and under the plot how many Runs each bucket holds, stacked
 * by model. The legend switches models off, and the volume bars follow.
 */
export function modelTrendOption(p: ChartPalette, data: TrendData, metric: TrendMetric, colorOf: (model: string) => string, text: TrendText): EChartsOption {
  const lines = trendLines(data);
  const unit = data.unit;
  const times = [...new Set(lines.flatMap((line) => line.points.map((point) => point.time)))].sort((a, b) => a - b);
  const rowsAt = (time: number) => lines.flatMap((line) => {
    const index = line.points.findIndex((point) => point.time === time);
    return index < 0 ? [] : [{ model: line.model, smooth: line.rolled[index][metric], raw: line.points[index][metric], n: line.points[index].n }];
  }).sort((a, b) => b.smooth - a.smooth);
  const timeAxis = (gridIndex: number, showLabels: boolean) => ({
    type: "time" as const, gridIndex, min: data.start, max: data.end === data.start ? data.start + 1 : data.end,
    axisLine: { lineStyle: { color: p.border } }, axisTick: { show: false }, splitLine: { show: false },
    axisLabel: { show: showLabels, color: p.muted, hideOverlap: true, formatter: (value: number) => dayOf(value, unit) },
    axisPointer: { show: true, lineStyle: { color: p.muted, type: "dashed" as const } },
  });
  return {
    useUTC: true,
    axisPointer: { link: [{ xAxisIndex: "all" }] },
    grid: [{ left: 48, right: 16, top: 12, height: "52%" }, { left: 48, right: 16, top: "70%", height: "13%" }],
    legend: { bottom: 0, itemWidth: 10, itemHeight: 10, icon: "roundRect", textStyle: { color: p.text }, data: lines.map((line) => line.model) },
    tooltip: {
      trigger: "axis",
      axisPointer: { type: "line" },
      formatter: (items) => {
        const list = (Array.isArray(items) ? items : [items]) as Array<{ axisValue?: number; seriesName?: string }>;
        const shown = new Set(list.map((item) => item.seriesName));
        const at = list[0]?.axisValue;
        if (at == null || times.length === 0) return "";
        const time = times.reduce((best, candidate) => (Math.abs(candidate - at) < Math.abs(best - at) ? candidate : best), times[0]);
        const rows = rowsAt(time).filter((row) => shown.has(row.model));
        if (rows.length === 0) return "";
        const body = rows.map((row) => `<div style="display:flex;gap:8px;align-items:center"><i style="width:10px;height:10px;border-radius:3px;background:${colorOf(row.model)}"></i><span style="flex:1">${escapeHtml(row.model)}</span><b>${pct(row.smooth)}</b><span style="min-width:76px;text-align:right;opacity:.7">${pct(row.raw)} · n=${row.n}</span></div>`);
        return `<div style="margin-bottom:4px"><b>${dayOf(time, unit)}</b></div>${body.join("")}<div style="margin-top:4px;opacity:.65;font-size:11px">${escapeHtml(text.rolling)}</div>`;
      },
    },
    xAxis: [timeAxis(0, false), timeAxis(1, true)],
    yAxis: [
      { type: "value" as const, gridIndex: 0, min: 0, max: 1, interval: 0.25, axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: p.muted, formatter: (value: number) => pct(value) }, splitLine: { lineStyle: { color: p.border, type: "dashed" as const } } },
      { type: "value" as const, gridIndex: 1, minInterval: 1, splitNumber: 2, axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: p.muted, formatter: (value: number) => String(value) }, splitLine: { show: false }, name: text.runs, nameLocation: "end" as const, nameGap: 6, nameRotate: 0, nameTextStyle: { color: p.muted, align: "right" as const } },
    ],
    series: lines.flatMap((line) => {
      const color = colorOf(line.model);
      const smooth: Array<[number, number]> = line.points.map((point, i) => [point.time, line.rolled[i][metric]]);
      const { solid, faint } = splitByTrust(smooth, line.support);
      const base = { smooth: true, smoothMonotone: "x" as const, showSymbol: false, itemStyle: { color }, emphasis: { focus: "series" as const, lineStyle: { width: 3.5 } } };
      return [
        { ...base, name: line.model, type: "line" as const, xAxisIndex: 0, yAxisIndex: 0, lineStyle: { color, width: 2.25 }, data: solid },
        { ...base, name: line.model, type: "line" as const, xAxisIndex: 0, yAxisIndex: 0, lineStyle: { color, width: 2.25, type: "dashed" as const, opacity: 0.55 }, data: faint },
        {
          name: line.model, type: "bar" as const, stack: "volume", xAxisIndex: 1, yAxisIndex: 1, barMaxWidth: 20, silent: true,
          itemStyle: { color: withAlpha(color, 0.45) },
          data: line.points.map((point) => [point.time, point.n]),
        },
      ];
    }),
  };
}
