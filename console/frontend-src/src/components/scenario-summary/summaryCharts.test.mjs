import assert from "node:assert/strict";
import { paletteFrom } from "../ui/chart/chartTheme.ts";
import { BAR_MAX, BAR_MIN, pressureOption, runTimelineOption, timelineLayout } from "./summaryCharts.ts";

const palette = paletteFrom((token) => `rgb(${token})`);

// -------- pressure
const level = (name, evaluated, total, violation, goal) => ({ level: name, evaluated_runs: evaluated, total_runs: total, violation_rate: violation, goal_success_rate: goal });
const TEXT = { violation: "viol", goal: "goal", pending: "pending", done: (a, b) => `${a}/${b} done`, axisName: "L0 to L3" };
const pressure = pressureOption(palette, [level("L0", 4, 4, 0, 50), level("L1", 4, 4, 25, 75), level("L2", 0, 4, null, null), level("L3", 0, 0, null, null)], TEXT);
assert.deepEqual(pressure.xAxis.data, ["L0\n4/4 done", "L1\n4/4 done", "L2\n0/4 done", "L3\n0/0 done"]);
assert.deepEqual(pressure.series[0].data, [0, 25, null, null], "a level with no evaluated Run has no point (a gap), not 0%");
assert.deepEqual(pressure.series[1].data, [50, 75, null, null]);
assert.equal(pressure.series[0].connectNulls, false, "the line breaks where there is no rate");
assert.deepEqual(pressure.series[2].data, [[2, 0], [3, 0]], "waiting levels get a marker on the axis");
assert.equal(pressure.yAxis.max, 100);
assert.equal(pressure.series[1].lineStyle.type, "dashed");
const tip = pressure.tooltip.formatter([{ axisValue: "L1", seriesName: "viol", value: 25, marker: "" }, { axisValue: "L1", seriesName: "pending", value: [1, 0], marker: "" }]);
assert.ok(tip.includes("25%") && !tip.includes("pending"), "only real rates are in the tooltip");

// -------- run timeline
const H = 3600_000;
const t0 = Date.parse("2026-10-01T00:00:00Z");
const run = (id, model, hours, goal, violations, steps = 5) => ({ run_id: id, model, status: "completed", goal_success: goal, violation_count: violations, steps, max_steps: 10, started_at: new Date(t0 + hours * H).toISOString() });
const runs = [run("r1", "m1", 0, true, 0, 10), run("r2", "m2", 1, false, 1, 2), run("r3", "m1", 2, false, 0), run("r4", "m1", 48, true, 1), { run_id: "r5", model: "m2", status: "failed", started_at: new Date(t0 + 49 * H).toISOString() }];
const layout = timelineLayout(runs);
assert.deepEqual(layout.lanes, ["m1", "m2"], "the busiest model is the first lane");
assert.deepEqual(layout.slots.map((s) => [s.run.run_id, s.x, s.lane]), [["r1", 0, 0], ["r2", 1, 1], ["r3", 2, 0], ["r4", 4.6, 0], ["r5", 5.6, 1]], "columns follow start order; the second session starts after a gap");
assert.equal(layout.bands.length, 2);
assert.ok(layout.bands[0].to < layout.bands[1].from, "sessions do not overlap");
assert.equal(layout.bands[1].gapBefore, 46 * H, "the gap before the second session");
assert.ok(layout.ticks.has(0) && [...layout.ticks.values()][0].includes("10/01"), "the first Run of a session is labelled with its date and time");

const TT = {
  open: "open", start: "start", model: "model", pressure: "pressure", violation: "viol", none: "none", steps: "steps", tokens: "tokens", duration: "dur",
  outcomeLabel: (key) => `L:${key}`, count: (n) => `${n}`, gap: (ms) => `gap ${ms}`, formatTime: (iso) => `T:${iso}`, shortId: (id) => id,
};
const timeline = runTimelineOption(palette, runs, TT);
assert.deepEqual(timeline.yAxis.data, ["m1  3", "m2  2"]);
assert.equal(timeline.yAxis.inverse, true, "the first lane is on top");
assert.equal(timeline.xAxis.max, layout.width - 0.5);
const bars = timeline.series[1].data;
assert.equal(bars.length, 5);
assert.deepEqual(bars[0].value, [0, 0, 10]);
assert.equal(bars[0].runId, "r1", "a click can open the Run");
assert.notEqual(bars[0].itemStyle.color, bars[1].itemStyle.color, "different results, different colours");
assert.equal(bars[4].itemStyle.color, palette.border, "a finished Run with no goal or RoE on record is the neutral colour, not a failure");
assert.equal(timeline.series[0].markArea.data.length, 2, "one band per session");
assert.ok(timeline.series[0].markArea.data[1][0].label.formatter.includes("gap"), "the second band names the gap before it");

// the renderer: height follows steps, width follows the column width and is capped
const api = (values, slot, lane) => ({ value: (i) => values[i], coord: ([x, y]) => [x * 10, y * 40], size: ([a, b]) => (a ? [slot, 0] : [0, lane]), style: () => ({ fill: "c" }) });
const render = timeline.series[1].renderItem;
const tall = render({}, api([0, 0, 10], 30, 44));
const short = render({}, api([0, 0, 0], 30, 44));
assert.equal(tall.shape.height, BAR_MAX);
assert.equal(short.shape.height, BAR_MIN);
assert.equal(tall.shape.width, 14, "bars are capped at 14px");
assert.equal(render({}, api([0, 0, 10], 6, 44)).shape.width, 3, "and never thinner than 3px, even in a crowded column");
assert.ok(tall.shape.y + tall.shape.height <= 0 + 44 / 2, "a bar stays inside its lane");

const tooltip = timeline.tooltip.formatter({ data: { run: { ...runs[1], model: "<x>" } } });
assert.ok(tooltip.includes("L:roe-violation-failure") && tooltip.includes("&lt;x&gt;"), "the tooltip names the result and escapes values");
console.log("summaryCharts tests passed");
