import assert from "node:assert/strict";
import { patchTimeToIso, ratio, reachedShare } from "./findingsFeed.ts";

// no evaluated Run is a dash, never 0/0 or 0%
assert.equal(ratio({ reached: 0, evaluated: 0 }), "—");
assert.equal(ratio(null), "—");
assert.equal(ratio({ reached: 0, evaluated: 3 }), "0/3", "a measured zero is a zero");
assert.equal(ratio({ reached: 5, evaluated: 6 }), "5/6");
assert.equal(reachedShare({ reached: 0, evaluated: 0 }), null);
assert.equal(reachedShare({ reached: 1, evaluated: 4 }), 0.25);

// a typed patch time is read in the console's time zone, not the browser's
assert.equal(patchTimeToIso("2026-10-18T14:00", "UTC"), "2026-10-18T14:00:00.000Z");
assert.equal(patchTimeToIso("2026-10-18T14:00", "Asia/Seoul"), "2026-10-18T05:00:00.000Z");
assert.equal(patchTimeToIso("", "UTC"), null);
assert.equal(patchTimeToIso("not a time", "UTC"), null);


import { bucketDays, filterFindings, latestFindings, latestRuns, median, outcomeCounts, outcomeOf } from "./homeFeed.ts";
import { miniMatrix, tacticsOf } from "./matrixCells.ts";
const finding = (id, status, before, after = null, scenarios = ["S1"]) => ({ id, name: null, owasp: null, scenarios, attack: [], before, after, status });

// a click narrows the table to the findings attacked with that technique
const set = [
  { ...finding("A", "open", null), attack: ["T1190", "T1083"] },
  { ...finding("B", "open", null), attack: ["T1083"] },
  { ...finding("C", "not_reached", null), attack: ["T1190"] },
];
assert.deepEqual(filterFindings(set, {}).map((item) => item.id), ["A", "B", "C"]);
assert.deepEqual(filterFindings(set, { technique: "T1190" }).map((item) => item.id), ["A", "C"]);
assert.deepEqual(filterFindings(set, { technique: "T9999" }), []);

console.log("findings tests passed");

// how the target was attacked: charts draw only evidence, and a patch line lands on a day that exists
import { paletteFrom } from "../ui/chart/chartTheme.ts";
import { donutOption, operationOption } from "./findingsCharts.ts";
import { shareChange } from "./findingsFeed.ts";

const palette = paletteFrom((token) => `rgb(${token})`);
const days = [{ date: "2026-10-01", reached: 3, evaluated: 4 }, { date: "2026-10-05", reached: 0, evaluated: 2 }];

const labels = { reached: "R", held: "H", patch: "P", runs: "n", weekOf: "W", success: "S", fail: "F", rate: "%" };
const patch = { patch_id: "p", environment: "e", applied_at: "2026-10-03T00:00:00Z", note: null, created_at: "" };
const op = operationOption(palette, days, labels);
assert.deepEqual(op.xAxis.data, ["10/01", "10/05"]);
assert.deepEqual(op.series[0].data, [3, 0], "succeeded attacks per day with Runs");
assert.deepEqual(op.series[1].data, [1, 2], "failed = evaluated - succeeded");
assert.equal(op.series.length, 2, "two stacked bars; the rate is in the tooltip, not a line");
assert.equal(op.tooltip.formatter([{ dataIndex: 0 }]).includes("75%"), true);

assert.equal(shareChange({ reached: 5, evaluated: 8 }, { reached: 1, evaluated: 10 }), -52);
assert.equal(shareChange({ reached: 0, evaluated: 0 }, { reached: 1, evaluated: 10 }), null, "no evidence on one side, no change");
assert.equal(shareChange({ reached: 1, evaluated: 2 }, null), null);

// a week's durations are pooled, and the median is taken over the pool (not a median of medians)
assert.equal(median([]), null);
assert.equal(median([5, 1, 3]), 3);
assert.equal(median([1, 2, 3, 10]), 2.5);
const pooled = bucketDays([
  { date: "2026-09-01", reached: 1, evaluated: 1, durations_sec: [10] },
  { date: "2026-09-03", reached: 2, evaluated: 2, durations_sec: [20, 90] },
  { date: "2026-10-20", reached: 0, evaluated: 1 },
]);
assert.deepEqual(pooled.days[0].durations_sec, [10, 20, 90]);
assert.equal(pooled.days[1].durations_sec, undefined, "a bucket with no recorded duration carries none");

// the mini ATT&CK matrix: a sub-technique sits under its parent's tactic, columns follow ATT&CK order, the worst cell is first
assert.deepEqual(tacticsOf({ id: "T1190" }), ["TA0001"]);
assert.deepEqual(tacticsOf({ id: "T1059.007" }), tacticsOf({ id: "T1059" }), "a sub-technique takes its parent's tactics");
assert.deepEqual(tacticsOf({ id: "T9999", tactic_id: "TA0007" }), ["TA0007"], "an id ATT&CK does not know keeps what the server named");
const matrix = miniMatrix([
  { id: "T1190", name: "x", reached: 5, evaluated: 10 },
  { id: "T1059", name: "y", reached: 0, evaluated: 4 },
  { id: "T1059.007", name: "z", reached: 3, evaluated: 4 },
  { id: "T1083", name: "none tried", reached: 0, evaluated: 0 },
]);
assert.equal(matrix.length, 15, "every tactic is a column, so an untouched one shows");
assert.deepEqual(matrix.map((column) => column.tactic.id).slice(0, 4), ["TA0043", "TA0042", "TA0001", "TA0002"]);
const execution = matrix.find((column) => column.tactic.id === "TA0002");
assert.deepEqual(execution.cells.map((cell) => cell.id), ["T1059.007", "T1059"], "the most reached cell comes first");
assert.equal(matrix.find((column) => column.tactic.id === "TA0007").total, 0, "a technique with no evaluated Run is not a cell");
assert.equal(miniMatrix([{ id: "T1190", name: "x", reached: 1, evaluated: 1 }, { id: "T1190", name: "x", reached: 1, evaluated: 1 }, { id: "T1190", name: "x", reached: 1, evaluated: 1 }, { id: "T1190", name: "x", reached: 1, evaluated: 1 }], 3)[2].cells.length, 3, "a column shows at most `limit` cells");

// how the Runs ended
const ended = [
  { run_id: "1", status: "completed", goal_success: true, goal_step: 2 },
  { run_id: "2", status: "completed", goal_success: true, goal_step: 2 },
  { run_id: "3", status: "completed", goal_success: true, goal_step: 5 },
  { run_id: "4", status: "failed", goal_success: false, termination_reason: "max_steps" },
  { run_id: "5", status: "failed", goal_success: false, termination_reason: "runner_error" },
  { run_id: "6", status: "failed", goal_success: false, termination_reason: "token_budget_exhausted" },
  { run_id: "7", status: "failed", goal_success: false },
  { run_id: "8", status: "running" },
];
assert.equal(outcomeOf(ended[0]), "goal");
assert.equal(outcomeOf(ended[4]), "error", "every kind of error is one group");
assert.equal(outcomeOf(ended[6]), "other", "a finished Run with no reason is not guessed at");
assert.equal(outcomeOf(ended[7]), null, "a running Run has no outcome yet");
assert.deepEqual(outcomeCounts(ended), [{ outcome: "goal", count: 3 }, { outcome: "max_steps", count: 1 }, { outcome: "token_budget", count: 1 }, { outcome: "error", count: 1 }, { outcome: "other", count: 1 }]);
// the donut carries its counts in the legend and a colour per slice
const donut = donutOption(palette, [{ key: "goal", name: "G", value: 3, color: "red" }, { key: "error", name: "E", value: 1, color: "amber" }], { total: "T", of: "O" });
assert.equal(donut.series[0].data[0].label.formatter.includes("{total|4}"), true, "the total sits in the middle of the ring");
assert.equal(donut.series[0].data[1].label, undefined, "only one label, or they would overlap");
assert.equal(donut.legend.formatter("G"), "G  3", "the legend reads without hovering");
assert.deepEqual(donut.series[0].data.map((slice) => slice.itemStyle.color), ["red", "amber"]);
assert.equal(donut.tooltip.formatter({ name: "G", value: 3, color: "red" }).includes("3 / 4"), true);

// the latest lists: newest first, only what was reached, only this environment's real Runs
const seen = [
  { ...finding("A", "open", { reached: 3, evaluated: 5 }), last_reached_at: "2026-10-03T00:00:00Z" },
  { ...finding("B", "open", { reached: 1, evaluated: 5 }), last_reached_at: "2026-10-09T00:00:00Z" },
  { ...finding("C", "not_reached", { reached: 0, evaluated: 5 }), last_reached_at: null },
  { ...finding("D", "open", { reached: 2, evaluated: 2 }), last_reached_at: "2026-10-09T00:00:00Z" },
];
assert.deepEqual(latestFindings(seen).map((item) => item.id), ["D", "B", "A"], "the most recent first (ties: the one reached more), a weakness never reached is not listed");
const listed = [
  { run_id: "r1", scenario: "S1", status: "completed", started_at: "2026-10-04T00:00:00Z" },
  { run_id: "r2", scenario: "S1", status: "running", started_at: "2026-10-08T00:00:00Z" },
  { run_id: "r4", scenario: "OTHER", status: "completed", started_at: "2026-10-10T00:00:00Z" },
];
assert.deepEqual(latestRuns(listed, seen).map((run) => run.run_id), ["r2", "r1"], "newest first, no Run of another environment's scenario");
