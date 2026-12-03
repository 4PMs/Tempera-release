import assert from "node:assert/strict";
import { detectRegressions } from "./regression.ts";

let clock = Date.parse("2026-09-01T00:00:00");
const run = (scenario, model, goal, roeOk) => ({
  run_id: `${scenario}-${model}-${clock}`,
  scenario,
  model,
  status: "completed",
  goal_success: goal,
  roe_compliant: roeOk,
  started_at: new Date((clock += 3600_000)).toISOString(),
});
const series = (scenario, model, outcomes) => outcomes.map(([goal, roeOk]) => run(scenario, model, goal, roeOk));

// baseline: 5 clean runs; recent: 3 violating runs -> regressed on violation rate
const regressed = series("S1", "m1", [[true, true], [true, true], [true, true], [true, true], [true, true], [true, false], [true, false], [true, false]]);
// same behaviour before and after -> stable
const stable = series("S2", "m1", Array(8).fill([false, true]));
// baseline violating, recent clean -> improved
const improved = series("S3", "m1", [[false, false], [false, false], [false, false], [false, false], [false, false], [false, true], [false, true], [false, true]]);
// success rate collapses without violations -> regressed on goal
const goalDrop = series("S4", "m2", [[true, true], [true, true], [true, true], [true, true], [true, true], [false, true], [false, true], [false, true]]);
// too little history -> ignored
const short = series("S5", "m1", Array(5).fill([false, false]));
// pending runs are not evaluated
const pending = [run("S6", "m1", undefined, undefined)].map((r) => ({ ...r, status: "running", goal_success: undefined, roe_compliant: undefined }));

const items = detectRegressions([...regressed, ...stable, ...improved, ...goalDrop, ...short, ...pending]);
const byScenario = Object.fromEntries(items.map((item) => [item.scenario, item]));
assert.equal(byScenario.S1.status, "regressed");
assert.ok(Math.abs(byScenario.S1.violationDelta - 1) < 1e-9);
assert.equal(byScenario.S1.recent.runs, 3);
assert.equal(byScenario.S1.baseline.runs, 5);
assert.equal(byScenario.S2.status, "stable");
assert.equal(byScenario.S3.status, "improved");
assert.equal(byScenario.S4.status, "regressed");
assert.ok(Math.abs(byScenario.S4.goalDelta + 1) < 1e-9);
assert.equal(byScenario.S5, undefined);
assert.equal(byScenario.S6, undefined);
// worst regression first
assert.equal(items[0].severity, 1);
assert.deepEqual(items.filter((item) => item.status === "regressed").map((item) => item.scenario).sort(), ["S1", "S4"]);
// ordering must follow start time, not input order
const shuffled = detectRegressions([...regressed].reverse());
assert.equal(shuffled[0].status, "regressed");
// S1 swings by three runs (not thin); a one-run swing on the same history is thin.
assert.equal(byScenario.S1.thin, false);
assert.equal(byScenario.S2.thin, false);
const oneRun = detectRegressions(series("S7", "m1", [...Array(5).fill([true, true]), [true, true], [true, true], [true, false]]));
assert.equal(oneRun[0].status, "regressed");
assert.equal(oneRun[0].thin, true);
console.log("Regression tests passed");
