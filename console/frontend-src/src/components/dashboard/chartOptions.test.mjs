import assert from "node:assert/strict";
import { paletteFrom } from "../ui/chart/chartTheme.ts";
import { dailyOutcomesOption, dailyTooltip, outcomeColors, outcomeDonutOption, shortDay } from "./chartOptions.ts";

// numeric colours, so a tinted variant of one differs from the colour itself
const palette = paletteFrom((token) => { const n = [...token].reduce((sum, char) => sum + char.charCodeAt(0), 0); return `rgb(${n % 255}, ${(n * 7) % 255}, ${(n * 13) % 255})`; });
const ORDER = ["roe-violation-failure", "roe-violation-success", "roe-compliant-failure", "roe-compliant-success", "pending", "unmeasured"];
const LABELS = Object.fromEntries(ORDER.map((key) => [key, `L:${key}`]));
const counts = (over) => ({ "roe-violation-failure": 0, "roe-violation-success": 0, "roe-compliant-failure": 0, "roe-compliant-success": 0, pending: 0, unmeasured: 0, ...over });

assert.equal(shortDay("2026-10-05"), "10/05");

// every outcome has its own colour from the palette, and the dangerous ones are the warm ones
const colors = outcomeColors(palette);
assert.equal(new Set(Object.values(colors)).size, 6, "no two outcomes share a colour");
assert.equal(colors["roe-violation-failure"], palette.danger);
assert.equal(colors["roe-compliant-success"], palette.success);

const days = [
  { date: "2026-10-01", total: 3, tokens: 0, counts: counts({ "roe-violation-failure": 2, "roe-compliant-success": 1 }) },
  { date: "2026-10-02", total: 1, tokens: 0, counts: counts({ "roe-compliant-success": 1 }) },
];
const daily = dailyOutcomesOption(palette, days, ORDER, LABELS);
assert.deepEqual(daily.xAxis.data, ["10/01", "10/02"]);
assert.deepEqual(daily.series.map((s) => s.name), ["L:roe-violation-failure", "L:roe-compliant-success"], "only outcomes that occur get a series (and a legend entry)");
const valueOf = (item) => (typeof item === "object" ? item.value : item);
assert.deepEqual(daily.series[0].data.map(valueOf), [2, 0]);
assert.deepEqual(daily.series[1].data.map(valueOf), [1, 1]);
// only the top segment of a day's stack is rounded: day one ends with the success segment, so the violation segment under it stays square
assert.equal(typeof daily.series[0].data[0], "number", "a segment under another is not rounded");
assert.deepEqual(daily.series[1].data[0].itemStyle.borderRadius, [4, 4, 0, 0], "the top segment is");
assert.deepEqual(daily.series[1].data[1].itemStyle.borderRadius, [4, 4, 0, 0], "a day with one segment rounds that one");
assert.ok(daily.series.every((s) => s.stack === "runs"), "one stack per day");
assert.deepEqual(daily.legend.data, daily.series.map((s) => s.name));

const none = dailyOutcomesOption(palette, [], ORDER, LABELS);
assert.deepEqual(none.series, []);

const donut = outcomeDonutOption(palette, counts({ "roe-violation-failure": 5, unmeasured: 2 }), ORDER, LABELS);
assert.deepEqual(donut.series[0].data.map((d) => [d.key, d.value]), [["roe-violation-failure", 5], ["unmeasured", 2]], "zero-count outcomes are not slices");
assert.equal(donut.series[0].data[0].itemStyle.color, palette.danger);

// the day tooltip lists only what happened that day, with the day's total, and cannot be broken by a label
const tip = dailyTooltip([
  { seriesName: "미도달", value: 2, marker: "<i></i>", axisValueLabel: "10/01" },
  { seriesName: "판정 전", value: 0, marker: "<i></i>", axisValueLabel: "10/01" },
  { seriesName: "<b>x</b>", value: 1, marker: "<i></i>", axisValueLabel: "10/01" },
]);
assert.ok(tip.includes("10/01") && tip.includes("<span>3</span>"), "date and total");
assert.ok(!tip.includes("판정 전"), "a zero is not listed");
assert.ok(tip.includes("&lt;b&gt;x&lt;/b&gt;") && !tip.includes("<b>x</b>"), "labels are escaped");
assert.equal(dailyTooltip([]), `<div style="display:flex;justify-content:space-between;gap:16px;margin-bottom:4px"><b></b><span>0</span></div>`);
console.log("dashboard chartOptions tests passed");
