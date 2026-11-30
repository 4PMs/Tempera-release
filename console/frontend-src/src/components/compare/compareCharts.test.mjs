import assert from "node:assert/strict";
import { paletteFrom, withAlpha } from "../ui/chart/chartTheme.ts";
import { MIN_TREND_RUNS, dotRadius, modelTrendOption, niceMax, quadrantOption, radarOption, share, splitByTrust, trendLines, zoneColors } from "./compareCharts.ts";

const palette = paletteFrom((token) => `rgb(${token})`);
const TEXT = { goal: "goal", violation: "viol", run: "Run", fewSamples: "(few)", successAxis: "x", violationAxis: "y" };

// withAlpha only retints rgb() colours
assert.equal(withAlpha("rgb(10, 20, 30)", 0.5), "rgba(10, 20, 30, 0.5)");
assert.equal(withAlpha("rgba(10, 20, 30, 0.9)", 0.1), "rgba(10, 20, 30, 0.1)");
assert.equal(withAlpha("#fff", 0.5), "#fff", "anything else is returned as it came");

// -------- quadrant
const points = [
  { key: "strong", goalRate: 0.9, violationRate: 0.1, evaluated: 20, rank: 1 },
  { key: "few", goalRate: 0.2, violationRate: 0.8, evaluated: 2, rank: 2 },
  { key: "none", goalRate: null, violationRate: null, evaluated: 0 },
];
const quadrant = quadrantOption(palette, points, (point) => `color:${point.key}`, TEXT);
const dots = quadrant.series[0].data;
assert.deepEqual(dots.map((d) => d.name), ["strong", "few"], "a model with no rates has no dot");
assert.deepEqual(dots[0].value, [0.9, 0.1]);
assert.equal(dots[0].label.formatter, "1", "the dot carries the number the table gave it");
assert.equal(dots[0].itemStyle.borderType, "solid");
assert.equal(dots[1].itemStyle.borderType, "dashed", "fewer than MIN_SAMPLE Runs: drawn as tentative");
assert.ok(dots[1].itemStyle.opacity < dots[0].itemStyle.opacity);
assert.ok(dots[0].symbolSize > dots[1].symbolSize, "more Runs, bigger dot");
assert.equal(dotRadius(0), 8);
assert.ok(dotRadius(1e9) <= 13, "the radius is capped");
assert.equal(quadrant.series[0].markArea.data.length, 4, "four quadrants");
assert.ok(quadrant.xAxis.min < 0 && quadrant.xAxis.max > 1, "a dot at 0% or 100% is not cut by the plot edge");
assert.deepEqual(quadrant.xAxis.axisLabel.customValues, [0, 0.25, 0.5, 0.75, 1], "ticks stay on the quarters");
assert.equal(zoneColors(palette).ideal, palette.success);
assert.ok(quadrant.tooltip.formatter({ data: { point: { key: "<m>", goalRate: 0.5, violationRate: 0.25, evaluated: 2 } } }).includes("&lt;m&gt;"), "model names are escaped in the tooltip");

// -------- radar
assert.equal(niceMax(0.05), 0.1);
assert.equal(niceMax(0.3), 0.4);
assert.equal(niceMax(5), 1);
assert.equal(share({ R1: 2 }, 4, "R1"), 0.5);
assert.equal(share({}, 0, "R1"), 0, "no Runs: a share of 0 for the outline");
const radar = radarOption(palette, [{ key: "m1", color: "rgb(1, 2, 3)", rank: 1, evaluated: 4, counts: { R1: 2, R3: 1 } }], { evaluated: 8, counts: { R1: 2 } }, "ALL");
assert.equal(radar.radar.indicator.length, 6, "one spoke per RoE rule");
assert.equal(radar.radar.indicator[0].max, niceMax(0.5 * 1.08), "the outer ring fits the data");
const outlines = radar.series[0].data;
assert.deepEqual(outlines.map((o) => o.name), ["m1", "ALL"], "the reference outline of all models comes last");
assert.equal(outlines[0].value[0], 0.5);
assert.equal(outlines[1].lineStyle.type, "dashed");
assert.equal(outlines[0].areaStyle.color, "rgba(1, 2, 3, 0.1)");
assert.deepEqual(radar.legend.data, ["m1", "ALL"], "the legend names every outline, the dashed total included");

// -------- model trend
const pt = (time, n, goalRate, violationRate = 0) => ({ time, n, goalRate, violationRate });
const D = 86_400_000;
const data = {
  unit: "day", start: 0, end: 4 * D,
  series: [
    { model: "m1", points: [pt(0, 5, 1), pt(D, 1, 0), pt(2 * D, 1, 0), pt(4 * D, 6, 1)] },
    { model: "m2", points: [pt(D, 4, 0.5)] },
  ],
};
const lines = trendLines(data);
assert.deepEqual(lines[0].support, [5, 6, 7, 8], "Runs behind each smoothed value: the 3-point window");
assert.deepEqual(lines[1].support, [4]);

// a stretch that rests on few Runs is the faint one; the joint point belongs to both
const split = splitByTrust([[0, 1], [1, 1], [2, 1], [3, 1]], [5, 2, 2, 6]);
assert.deepEqual(split.solid, [[0, null], [1, null], [2, 1], [3, 1]], "only the closing stretch is solid, and a gap keeps its own time");
assert.deepEqual(split.faint, [[0, 1], [1, 1], [2, 1], [3, null]], "the first two stretches have support below the threshold");
assert.equal(MIN_TREND_RUNS, 3);
const single = splitByTrust([[0, 1]], [5]);
assert.deepEqual([single.solid, single.faint], [[[0, null]], [[0, null]]], "one point has no stretch");

// every datum on the time axis carries its own time, gaps included: a bare null would slide the line along the axis
const allTimed = (series) => series.data.every((d) => (Array.isArray(d) ? typeof d[0] === "number" : typeof d.value[0] === "number"));
const color = (model) => `col:${model}`;
const trend = modelTrendOption(palette, data, "goalRate", color, { runs: "Run", rolling: "rolling", raw: "raw", faint: "faint" });
const names = trend.series.map((s) => `${s.type}:${s.name}`);
assert.deepEqual(names, ["line:m1", "line:m1", "bar:m1", "line:m2", "line:m2", "bar:m2"], "every model has a solid line, a faint line and its share of the volume bars (the per-bucket values are in the tooltip, not dots)");
assert.ok(trend.series.every(allTimed), "no datum has lost its time");
assert.deepEqual(trend.series[0].data.map((d) => d[0]), [0, D, 2 * D, 4 * D], "the solid line has a datum for every bucket time of its model");
assert.deepEqual(trend.legend.data, ["m1", "m2"], "the legend lists each model once, and switches all four of its series together");
assert.ok(trend.series.filter((s) => s.type === "bar").every((s) => s.stack === "volume"), "volume bars stack per bucket");
assert.ok(trend.series.every((s) => s.type !== "scatter"), "no per-bucket dots: those values are in the tooltip");
assert.equal(trend.yAxis[1].axisLabel.show !== false, true, "the volume bars have a scale");
assert.equal(trend.useUTC, true);

// the tooltip reads the bucket nearest the pointer and only lists the models still switched on
const html = trend.tooltip.formatter([{ axisValue: D + 100, seriesName: "m1" }, { axisValue: D + 100, seriesName: "m2" }]);
assert.ok(html.includes("m1") && html.includes("m2") && html.includes("n=4"), "both models at the 2nd bucket");
const onlyOne = trend.tooltip.formatter([{ axisValue: D, seriesName: "m2" }]);
assert.ok(onlyOne.includes("m2") && !onlyOne.includes("m1"), "a model switched off in the legend is not listed");
assert.equal(trend.tooltip.formatter([{ axisValue: 99 * D, seriesName: "nobody" }]), "", "nothing to show for a model that is not drawn");
console.log("compareCharts tests passed");
