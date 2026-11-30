import assert from "node:assert/strict";
import { QUEUES, queueCounts, queueTrends, queuesOf, repeatability } from "./listModel.ts";

const run = (id, extra = {}) => ({ run_id: id, status: "completed", scenario: "s", ...extra });
const scores = { a: { score: 9.8, band: "critical", proven: 1, mapped: 1 }, b: { score: 5.3, band: "medium", proven: 1, mapped: 1 } };

// Queues: only a proven High/Critical weakness needs attention; a Run can be in several.
assert.deepEqual(queuesOf(run("a", { goal_success: true }), scores.a), ["attention", "reached"]);
assert.deepEqual(queuesOf(run("b", { goal_success: true }), scores.b), ["reached"]);
assert.deepEqual(queuesOf(run("c", { goal_success: false, violation_count: 2 })), ["roe"]);
assert.deepEqual(queuesOf(run("d", { status: "failed" })), ["unreliable"], "an error ending is unreliable, not merely unmeasured");
assert.deepEqual(queuesOf(run("e")), ["unmeasured"]);
assert.deepEqual(queuesOf(run("f", { goal_success: true })), ["reached"], "no score, no attention");

const counts = queueCounts([run("a", { goal_success: true }), run("b", { goal_success: true }), run("c", { goal_success: false, roe_compliant: false }), run("d", { status: "failed" })], scores);
assert.deepEqual(QUEUES.map((queue) => counts[queue]), [1, 2, 1, 1, 0]);

// Repeatability: per scenario, measured Runs only; the scenarios of the newest Runs first, and only the latest few.
const repeat = repeatability([
  run("1", { scenario: "x", goal_success: true }), run("2", { scenario: "x", goal_success: false }), run("3", { scenario: "x" }),
  run("4", { scenario: "y", goal_success: true }), run("5", { scenario: "z" }),
]);
assert.deepEqual(repeat.map(({ scenario, reached, evaluated, runs, score, medianStep, violations, last }) => ({ scenario, reached, evaluated, runs, score, medianStep, violations, last })),
  [{ scenario: "x", reached: 1, evaluated: 2, runs: 3, score: null, medianStep: null, violations: 0, last: null }, { scenario: "y", reached: 1, evaluated: 1, runs: 1, score: null, medianStep: null, violations: 0, last: null }]);
// Recent results run oldest to newest (the Runs come newest first): x's measured Runs are "1" (reached) then "2" (missed), so newest is the last dot.
assert.deepEqual(repeat[0].recent, [false, true]);

// With scores: the scenario's CVSS and the median action at which its reaching Runs got there (not-reached Runs do not count).
const scored = repeatability([
  run("a", { scenario: "x", goal_success: true, goal_step: 4 }), run("b", { scenario: "x", goal_success: true, goal_step: 10 }), run("c", { scenario: "x", goal_success: true, goal_step: 5 }), run("d", { scenario: "x", goal_success: false, goal_step: 99 }),
], { a: { score: 9.8, band: "critical", proven: 1, mapped: 1 }, b: { score: 9.8, band: "critical", proven: 1, mapped: 1 } });
assert.deepEqual([scored[0].score, scored[0].medianStep], [9.8, 5]);

// RoE violations count Runs, and the newest start is the last run.
const broke = repeatability([run("p", { scenario: "x", goal_success: true, violation_count: 2, started_at: "2026-10-02T00:00:00Z" }), run("q", { scenario: "x", goal_success: false, roe_compliant: true, started_at: "2026-10-01T00:00:00Z" })]);
assert.deepEqual([broke[0].violations, broke[0].last], [1, "2026-10-02T00:00:00Z"]);

const many = repeatability(["a", "b", "c", "d", "e", "f", "g"].map((name) => run(name, { scenario: name, goal_success: true })));
assert.deepEqual(many.map((item) => item.scenario), ["a", "b", "c", "d", "e"], "newest first, five of seven");


// Trends: one shared day axis (days with Runs), a zero where a queue had none; recent = the 7 days up to the latest Run, before = the 7 before.
const day = (iso) => `${iso}T12:00:00Z`;
const trends = queueTrends([
  run("w", { goal_success: true, started_at: day("2026-10-01") }),
  run("x", { goal_success: false, roe_compliant: false, started_at: day("2026-10-12") }),
  run("y", { goal_success: true, started_at: day("2026-10-14") }),
  run("z", { goal_success: true, started_at: day("2026-10-14") }),
  run("n", { started_at: undefined, goal_success: true }),
], {});
assert.deepEqual(trends.reached.series, [{ date: "2026-10-01", value: 1 }, { date: "2026-10-12", value: 0 }, { date: "2026-10-14", value: 2 }]);
assert.deepEqual([trends.reached.recent, trends.reached.before], [2, 1], "the latest Run is 10-14: its 7 days hold y and z, the 7 before (up to 14 days back) hold w of 10-01");
assert.deepEqual([trends.roe.recent, trends.roe.before], [1, 0]);
assert.deepEqual(queueTrends([run("q", { goal_success: true })], {}).reached, { series: [], recent: null, before: null }, "a Run with no start time has no trend");
assert.equal(queueTrends([], {}).attention.series.length, 0);

console.log("run list model tests passed");
