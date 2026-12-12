import assert from "node:assert/strict";
import { summarizeRuns, groupStats, dailyOutcomes, dayRates, periodChange, severityBuckets } from "./stats.ts";

const run = (id, extra) => ({ run_id: id, status: "completed", ...extra });
const runs = [
  run("a", { goal_success: true, roe_compliant: true, model: "m1", scenario: "s1" }),
  run("b", { goal_success: true, roe_compliant: false, model: "m1", scenario: "s1" }),
  run("c", { goal_success: false, roe_compliant: true, model: "m2", scenario: "s2" }),
  run("d", { status: "running", model: "m2", scenario: "s2" }),
];
const all = summarizeRuns(runs);
assert.equal(all.evaluated, 3);
assert.equal(all.goalSuccess, 2);
assert.equal(all.violated, 1);
assert.equal(summarizeRuns([]).goalRate, null);
const models = groupStats(runs, (r) => r.model);
assert.deepEqual(models.map((m) => [m.key, m.evaluated]), [["m1", 2], ["m2", 1]]);
assert.equal(groupStats(runs, () => undefined).length, 0);
const days = dailyOutcomes([run("x", { started_at: "2026-09-02T12:00:00", goal_success: true, roe_compliant: true }), run("y", { started_at: "2026-09-01T12:00:00", goal_success: false, roe_compliant: false }), run("z", { started_at: "2026-09-02T13:00:00", goal_success: false, roe_compliant: true }), run("n", {})]);
assert.deepEqual(days.map((d) => [d.date, d.total]), [["2026-09-01", 1], ["2026-09-02", 2]]);
assert.equal(days[1].counts["roe-compliant-success"], 1);
assert.equal(dailyOutcomes(days.length ? [run("q", { started_at: "2026-09-03T12:00:00" })] : [], 1).length, 1);

// dayRates / periodChange
const rated = dayRates(days[1]);
assert.equal(rated.evaluated, 2);
assert.equal(rated.goalRate, 0.5);
assert.equal(rated.violationRate, 0);
assert.equal(dayRates({ date: "d", total: 1, tokens: 0, counts: { "roe-violation-failure": 0, "roe-violation-success": 0, "roe-compliant-failure": 0, "roe-compliant-success": 0, pending: 1, unmeasured: 0 } }).goalRate, null);
assert.equal(dayRates({ date: "d", total: 2, tokens: 0, counts: { "roe-violation-failure": 0, "roe-violation-success": 0, "roe-compliant-failure": 1, "roe-compliant-success": 0, pending: 0, unmeasured: 1 } }).evaluated, 1, "an unmeasured Run is not in the denominator");
assert.equal(days[1].tokens, 0);
const at = (day, extra) => run(`${day}-${Math.random()}`, { started_at: `2026-09-${day}T12:00:00`, ...extra });
const history = [at("20", { goal_success: true, roe_compliant: true }), at("19", { goal_success: false, roe_compliant: true }), at("10", { goal_success: false, roe_compliant: false }), at("11", { goal_success: false, roe_compliant: false }), at("01", { goal_success: true, roe_compliant: true })];
const change = periodChange(history, 7);
assert.equal(change.recentRuns, 2); // 14th..20th
assert.equal(change.previousRuns, 2); // 7th..13th
assert.equal(change.recent.goalRate, 0.5);
assert.equal(change.previous.violationRate, 1);
assert.equal(periodChange([], 7).recentRuns, 0);

// A finished Run with no goal/RoE record is unmeasured: left out of every rate, never counted as "failed" or "compliant".
const finished = (id, extra) => run(id, { status: "failed", ...extra });
const mixed = [finished("a", { goal_success: true, roe_compliant: true }), finished("b", { goal_success: false, roe_compliant: false }), finished("c", {}), finished("d", { goal_success: true })];
const mixedStats = summarizeRuns(mixed);
assert.equal(mixedStats.evaluated, 2, "c has neither axis and d has no RoE record");
assert.equal(mixedStats.goalRate, 0.5);
assert.equal(mixedStats.violationRate, 0.5);
// severityBuckets: coloured by worst reported finding, not by RoE outcome; a day with a violation but no finding
// still counts as "none", and an in-progress Run counts as "pending" regardless of what it has broken so far.
const withFinding = (id, extra, severity) => run(id, { ...extra, assessment: severity ? { conclusion: "finding_confirmed", findings: [{ severity }] } : undefined });
const sevRuns = [
  withFinding("p", { started_at: "2026-09-02T09:00:00" }, "high"),
  withFinding("q", { started_at: "2026-09-02T14:00:00" }, "critical"),
  withFinding("r", { started_at: "2026-09-01T10:00:00", roe_compliant: false }, null),
  run("s", { started_at: "2026-09-02T11:00:00", status: "running" }),
];
const dayBuckets = severityBuckets(sevRuns, "day", 14);
assert.deepEqual(dayBuckets.map((b) => [b.key, b.total]), [["2026-09-01", 1], ["2026-09-02", 3]]);
assert.equal(dayBuckets[1].counts.critical, 1);
assert.equal(dayBuckets[1].counts.high, 1);
assert.equal(dayBuckets[1].counts.pending, 1, "the still-running Run is pending, not none");
assert.equal(dayBuckets[0].counts.none, 1);
assert.equal(dayBuckets[0].violations, 1, "the RoE violation is kept as a count even though it does not change the colour");
const hourBuckets = severityBuckets(sevRuns, "hour", 36);
assert.equal(hourBuckets.length, 4, "the two 09/02 findings split into their own hours");
assert.ok(hourBuckets.every((b) => /^\d{4}-\d{2}-\d{2}T\d{2}$/.test(b.key)));

console.log("Dashboard stats tests passed");
