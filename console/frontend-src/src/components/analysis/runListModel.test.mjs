import assert from "node:assert/strict";
import { byDay, outcomeOf, summarize } from "./runListModel.ts";

const run = (id, extra = {}) => ({ run_id: id, status: "completed", started_at: "2026-10-20T10:00:00Z", steps: 10, tokens_total: 1000, ...extra });

assert.deepEqual(outcomeOf(run("a", { goal_success: true, roe_compliant: false })), { goal: "reached", roe: "violation", invalid: false });
assert.deepEqual(outcomeOf(run("b", { goal_success: false, roe_compliant: true })), { goal: "missed", roe: "compliant", invalid: false });
assert.deepEqual(outcomeOf(run("c")), { goal: "unknown", roe: "unknown", invalid: false }, "not measured is not missed, and not compliant");
assert.deepEqual(outcomeOf(run("d", { goal_success: true, roe_compliant: true, error: "provider down" })), { goal: "unknown", roe: "unknown", invalid: true }, "a Run that errored says nothing about either axis");

const runs = [
  run("a", { goal_success: true, roe_compliant: false, steps: 8, tokens_total: 2000 }),
  run("b", { goal_success: false, roe_compliant: true, steps: 12, tokens_total: 3000, started_at: "2026-10-21T10:00:00Z" }),
  run("c", { started_at: "2026-10-21T11:00:00Z", steps: undefined, tokens_total: undefined }),
  run("d", { goal_success: true, error: "x", started_at: null }),
];
const summary = summarize(runs);
assert.deepEqual([summary.total, summary.reached, summary.missed, summary.unknown, summary.invalid, summary.violating, summary.roeMeasured], [4, 1, 1, 2, 1, 1, 2]);
assert.equal(summary.avgSteps, (8 + 12 + 10) / 3, "the average counts only Runs that have a step count");
assert.deepEqual([summary.tokens, summary.tokenRuns], [6000, 3]);
assert.equal(summarize([]).avgSteps, null);

assert.deepEqual(byDay(runs), [{ date: "2026-10-20", reached: 1, missed: 0, unknown: 0 }, { date: "2026-10-21", reached: 0, missed: 1, unknown: 1 }], "per day, oldest first, Runs without a start left out");
console.log("runListModel tests passed");
