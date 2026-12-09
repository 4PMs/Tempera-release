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
import { shareChange } from "./findingsFeed.ts";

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
