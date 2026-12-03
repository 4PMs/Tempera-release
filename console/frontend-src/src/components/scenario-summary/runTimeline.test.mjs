import assert from "node:assert/strict";
import { buildTimeline, countOutcomes, outcomeOf, ratesOf } from "./runTimeline.ts";

const H = 3600_000;
const t0 = Date.parse("2026-10-01T00:00:00Z");
const run = (id, model, hours, goal, violations) => ({ run_id: id, model, status: "completed", goal_success: goal, violation_count: violations, started_at: new Date(t0 + hours * H).toISOString() });

assert.equal(outcomeOf({ run_id: "a", goal_success: true, violation_count: 2 }), "roe-violation-success");
assert.equal(outcomeOf({ run_id: "a", goal_success: false, violation_count: 0 }), "roe-compliant-failure");
assert.equal(outcomeOf({ run_id: "a", goal_success: false, roe_compliant: true }), "roe-compliant-failure", "roe_compliant wins over a missing count");
// a Run with nothing recorded is neither "failed" nor "compliant"
assert.equal(outcomeOf({ run_id: "a", status: "failed" }), "unmeasured");
assert.equal(outcomeOf({ run_id: "a", status: "failed", goal_success: false }), "unmeasured", "goal without any RoE record is not enough");
assert.equal(outcomeOf({ run_id: "a", status: "running" }), "pending");

// newest-first input, like the API: sessions come out oldest first
const runs = [
  run("r6", "m2", 50, false, 0),
  run("r5", "m1", 49, true, 1),
  run("r4", "m1", 48, true, 0),
  run("r3", "m1", 2, false, 1),
  run("r2", "m2", 1, true, 0),
  run("r1", "m1", 0, false, 0),
];
const timeline = buildTimeline(runs);
assert.equal(timeline.sessions.length, 2);
assert.deepEqual(timeline.sessions[0].runs.map((r) => r.run_id), ["r1", "r2", "r3"]);
assert.deepEqual(timeline.sessions[1].runs.map((r) => r.run_id), ["r4", "r5", "r6"]);
assert.equal(timeline.sessions[0].gapBefore, null);
assert.equal(timeline.sessions[1].gapBefore, 46 * H); // 48h start minus the 2h start of r3 (no finished_at)
assert.deepEqual(timeline.models.map((m) => m.model), ["m1", "m2"]);
assert.equal(timeline.models[0].rates.runs, 4);
// columns = busiest lane in the session
assert.equal(timeline.sessions[0].columns, 2);
assert.equal(timeline.sessions[1].columns, 2);
assert.equal(timeline.first, t0);
assert.equal(timeline.last, t0 + 50 * H);

// a run within the gap joins the session
assert.equal(buildTimeline([run("a", "m", 0, true, 0), run("b", "m", 5, true, 0)]).sessions.length, 1);
assert.equal(buildTimeline([run("a", "m", 0, true, 0), run("b", "m", 7, true, 0)]).sessions.length, 2);
// runs without a timestamp form their own trailing session and do not break the rest
const mixed = buildTimeline([{ run_id: "x", goal_success: true }, run("a", "m", 0, true, 0)]);
assert.equal(mixed.sessions.length, 2);
assert.equal(mixed.sessions[1].start, null);
assert.equal(mixed.models.length, 2);
assert.deepEqual(ratesOf([]), { runs: 0, evaluated: 0, goalRate: null, violationRate: null }, "no Runs: no rate, not 0%");
const rated = ratesOf([run("a", "m", 0, true, 1), run("b", "m", 1, false, 0), { run_id: "c", model: "m", status: "failed" }]);
assert.deepEqual(rated, { runs: 3, evaluated: 2, goalRate: 0.5, violationRate: 0.5 }, "the unmeasured Run is in the count but not in the rates");
assert.equal(buildTimeline([]).sessions.length, 0);
assert.deepEqual(countOutcomes(runs), { "roe-violation-failure": 1, "roe-violation-success": 1, "roe-compliant-failure": 2, "roe-compliant-success": 2, pending: 0, unmeasured: 0 });
console.log("Run timeline tests passed");
