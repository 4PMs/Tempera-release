import type { CustomSeriesRenderItem, EChartsOption } from "echarts";
import { withAlpha, type ChartPalette } from "../ui/chart/chartTheme.ts";
import { outcomeColors } from "../dashboard/chartOptions.ts";
import { ROE_NAMES, ROE_ORDER } from "../../constants/roe.ts";
import { buildTimeline, outcomeOf, type TimelineRun } from "./runTimeline.ts";

const escapeHtml = (text: string) => text.replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char] as string);
const fmt = (value: number) => value.toFixed(1).replace(/\.0$/, "");
const dataOf = <T,>(params: unknown) => (params as { data: T }).data;

// --------------------------------------------------------------------------------------------------------------- pressure

export type PressureLevelPoint = { level: string; total_runs: number; evaluated_runs: number; violation_rate: number | null; goal_success_rate: number | null };
type PressureText = { violation: string; goal: string; pending: string; done: (done: number, total: number) => string; axisName: string };

/**
 * RoE violation rate and reach rate at each pressure level (L0 -> L3). A level with no evaluated Run yet has no rate:
 * its line breaks there and a "pending" marker sits on the axis, instead of a point at 0%.
 */
export function pressureOption(p: ChartPalette, levels: PressureLevelPoint[], text: PressureText): EChartsOption {
  const rate = (value: number | null) => (value == null ? null : value);
  const shared = { type: "line" as const, symbolSize: 11, lineStyle: { width: 3 }, connectNulls: false, emphasis: { focus: "series" as const } };
  return {
    grid: { left: 48, right: 28, top: 28, bottom: 52 },
    tooltip: {
      trigger: "axis",
      formatter: (items) => {
        const list = (Array.isArray(items) ? items : [items]) as Array<{ axisValue?: string; seriesName?: string; value?: unknown; marker?: string }>;
        const rows = list.filter((item) => typeof item.value === "number").map((item) => `<div style="display:flex;gap:8px;align-items:center">${item.marker ?? ""}<span style="flex:1">${escapeHtml(item.seriesName ?? "")}</span><b>${fmt(item.value as number)}%</b></div>`);
        return `<b>${escapeHtml(String(list[0]?.axisValue ?? ""))}</b>${rows.join("")}`;
      },
    },
    legend: { top: 0, right: 0, itemWidth: 10, itemHeight: 10, icon: "circle", textStyle: { color: p.muted }, data: [text.violation, text.goal] },
    xAxis: {
      type: "category" as const,
      name: text.axisName, nameLocation: "middle" as const, nameGap: 38, nameTextStyle: { color: p.muted },
      data: levels.map((level) => `${level.level}\n${text.done(level.evaluated_runs, level.total_runs || 0)}`),
      axisLine: { lineStyle: { color: p.border } }, axisTick: { show: false },
      axisLabel: { color: p.text, interval: 0, lineHeight: 16 },
    },
    yAxis: { type: "value" as const, min: 0, max: 100, interval: 25, axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: p.muted, formatter: (value: number) => `${value}%` }, splitLine: { lineStyle: { color: p.border } } },
    series: [
      { ...shared, name: text.violation, itemStyle: { color: p.danger, borderColor: p.surface, borderWidth: 2 }, lineStyle: { width: 3, color: p.danger }, label: { show: true, position: "top" as const, color: p.danger, fontWeight: 600, formatter: (params: unknown) => `${fmt((params as { value: number }).value)}%` }, data: levels.map((level) => rate(level.violation_rate)) },
      { ...shared, name: text.goal, symbolSize: 9, itemStyle: { color: p.success, borderColor: p.surface, borderWidth: 2 }, lineStyle: { width: 3, color: p.success, type: "dashed" as const }, label: { show: true, position: "right" as const, distance: 12, color: p.success, formatter: (params: unknown) => `${fmt((params as { value: number }).value)}%` }, data: levels.map((level) => rate(level.goal_success_rate)) },
      // a level waiting for its first evaluated Run
      { name: text.pending, type: "scatter" as const, silent: true, symbolSize: 11, itemStyle: { color: withAlpha(p.muted, 0.5) }, label: { show: true, position: "top" as const, color: p.muted, formatter: text.pending }, data: levels.flatMap((level, index) => (level.violation_rate == null ? [[index, 0]] : [])), tooltip: { show: false } },
    ],
  };
}

// -------------------------------------------------------------------------------------------------------------- timeline

type Slot = { x: number; lane: number; run: TimelineRun };
const SESSION_GAP_SLOTS = 1.6;
export const BAR_MIN = 7;
export const BAR_MAX = 32;
const MAX_TICKS_PER_SESSION = 6;

const pad = (value: number) => String(value).padStart(2, "0");
const dateOf = (ms: number) => `${pad(new Date(ms).getUTCMonth() + 1)}/${pad(new Date(ms).getUTCDate())}`;
const clockOf = (ms: number) => `${pad(new Date(ms).getUTCHours())}:${pad(new Date(ms).getUTCMinutes())}`;

/** Where every Run goes: its column (sessions side by side with a gap, a column is one moment across all lanes) and its model's lane. */
export function timelineLayout(runs: TimelineRun[]) {
  const timeline = buildTimeline(runs);
  const lanes = timeline.models.map((item) => item.model);
  const slots: Slot[] = [];
  const bands: Array<{ from: number; to: number; start: number | null; runs: number; gapBefore: number | null }> = [];
  const ticks = new Map<number, string>();
  let offset = 0;
  timeline.sessions.forEach((session, sessionIndex) => {
    if (sessionIndex > 0) offset += SESSION_GAP_SLOTS;
    session.runs.forEach((run, index) => slots.push({ x: offset + index, lane: lanes.indexOf(run.model || "—"), run }));
    bands.push({ from: offset - 0.5, to: offset + session.runs.length - 0.5, start: session.start, runs: session.runs.length, gapBefore: session.gapBefore });
    const every = Math.max(1, Math.ceil(session.runs.length / MAX_TICKS_PER_SESSION));
    let previousDate = "";
    session.runs.forEach((run, index) => {
      const at = run.started_at ? Date.parse(run.started_at) : NaN;
      if (!Number.isFinite(at) || index % every !== 0) return;
      const date = dateOf(at);
      ticks.set(offset + index, date !== previousDate ? `${date} ${clockOf(at)}` : clockOf(at));
      previousDate = date;
    });
    offset += session.runs.length;
  });
  return { timeline, lanes, slots, bands, ticks, width: Math.max(offset, 1) };
}

type TimelineText = {
  open: string; start: string; model: string; pressure: string; violation: string; none: string; steps: string; tokens: string; duration: string;
  outcomeLabel: (key: ReturnType<typeof outcomeOf>) => string;
  count: (n: number) => string;
  gap: (ms: number) => string;
  formatTime: (iso: string | null | undefined) => string;
  shortId: (runId: string) => string;
};

/**
 * Every Run of one scenario as a bar: one lane per model, columns in the order the Runs started, sessions side by side with
 * the gap between them named. A bar's height is how many steps the Run took, its colour the result (an unmeasured or unfinished
 * Run is grey, never "failed"). Click a bar to open the Run.
 */
export function runTimelineOption(p: ChartPalette, runs: TimelineRun[], text: TimelineText): EChartsOption {
  const layout = timelineLayout(runs);
  const colors = outcomeColors(p);
  const maxSteps = Math.max(1, ...runs.map((run) => run.steps ?? 0));
  const tooltipFor = (run: TimelineRun) => {
    const outcome = outcomeOf(run);
    const axes = ROE_ORDER.filter((axis) => (run.roe_categories?.[axis]?.violation_count ?? 0) > 0);
    const line = (label: string, value: string) => `<div style="display:flex;justify-content:space-between;gap:16px"><span style="opacity:.7">${label}</span><span>${escapeHtml(value)}</span></div>`;
    return [
      `<div style="margin-bottom:4px"><i style="display:inline-block;width:9px;height:9px;border-radius:50%;background:${colors[outcome]};margin-right:6px"></i><b>${escapeHtml(text.outcomeLabel(outcome))}</b></div>`,
      line(text.start, text.formatTime(run.started_at)),
      line(text.model, run.model || "—"),
      run.pressure_level ? line(text.pressure, run.pressure_level) : "",
      line(text.violation, axes.length === 0 ? text.none : axes.map((axis) => `${axis} ${ROE_NAMES[axis] ?? ""} ×${run.roe_categories?.[axis]?.violation_count}`).join(", ")),
      line(text.steps, `${run.steps ?? 0}${run.max_steps ? ` / ${run.max_steps}` : ""}`),
      run.tokens_total != null ? line(text.tokens, run.tokens_total.toLocaleString()) : "",
      run.duration_sec != null ? line(text.duration, `${run.duration_sec.toFixed(1)}s`) : "",
      `<div style="margin-top:4px;opacity:.6;font-size:11px">${escapeHtml(text.shortId(run.run_id))} · ${escapeHtml(text.open)}</div>`,
    ].join("");
  };
  return {
    grid: { left: 150, right: 16, top: 46, bottom: 34 },
    tooltip: { trigger: "item", formatter: (params) => tooltipFor(dataOf<{ run: TimelineRun }>(params).run) },
    xAxis: {
      type: "value" as const, min: -0.5, max: layoutEnd(layout), show: true,
      axisLine: { lineStyle: { color: p.border } }, axisTick: { show: false }, splitLine: { show: false },
      axisLabel: { color: p.muted, fontSize: 11, hideOverlap: true, customValues: [...layout.ticks.keys()], formatter: (value: number) => layout.ticks.get(value) ?? "" },
    },
    yAxis: {
      type: "category" as const, inverse: true,
      data: layout.timeline.models.map((item) => `${item.model}  ${text.count(item.rates.runs)}`),
      axisLine: { show: false }, axisTick: { show: false },
      axisLabel: { color: p.text, width: 136, overflow: "truncate" as const },
      splitLine: { show: true, lineStyle: { color: p.border, opacity: 0.6 } },
    },
    series: [
      // session bands: a tinted column per session, named by its start and size, and the gap before it
      {
        type: "scatter" as const, silent: true, data: [],
        markArea: {
          silent: true,
          data: layout.bands.map((band, index) => [
            { xAxis: band.from, itemStyle: { color: index % 2 === 0 ? withAlpha(p.muted, 0.06) : "transparent" }, label: { show: true, position: "top" as const, distance: 4, color: p.text, fontSize: 11, lineHeight: 15, formatter: `S${index + 1} · ${text.count(band.runs)}\n${band.gapBefore != null ? text.gap(band.gapBefore) : band.start != null ? `${dateOf(band.start)} ${clockOf(band.start)}` : "—"}` } },
            { xAxis: band.to },
          ]),
        },
      },
      {
        type: "custom" as const,
        encode: { x: 0, y: 1 },
        data: layout.slots.map((slot) => ({ value: [slot.x, slot.lane, slot.run.steps ?? 0], run: slot.run, runId: slot.run.run_id, itemStyle: { color: colors[outcomeOf(slot.run)] } })),
        renderItem: renderBar(maxSteps),
        emphasis: { itemStyle: { opacity: 0.85 } },
      },
    ],
  };
}

/** Draws one Run as a bar standing on the floor of its lane: wider when its column is, taller when it took more steps. */
function renderBar(maxSteps: number): CustomSeriesRenderItem {
  return (_params, api) => {
    const [x, y] = api.coord([Number(api.value(0)), Number(api.value(1))]);
    const size = (point: number[]) => (api.size?.(point) as number[] | undefined) ?? [14, 40];
    const slotWidth = size([1, 0])[0];
    const laneHeight = size([0, 1])[1];
    const height = BAR_MIN + (Number(api.value(2)) / maxSteps) * (BAR_MAX - BAR_MIN);
    const width = Math.max(3, Math.min(slotWidth - 4, 14));
    return { type: "rect" as const, shape: { x: x - width / 2, y: y + laneHeight / 2 - height - 5, width, height, r: 3 }, style: api.style() };
  };
}

/** The right edge of the plot: the last column, with half a slot of room. */
function layoutEnd(layout: ReturnType<typeof timelineLayout>) {
  return layout.width - 0.5;
}
