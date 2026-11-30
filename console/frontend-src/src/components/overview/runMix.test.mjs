import assert from "node:assert/strict";
import { outcomeCounts, reachedOutcome } from "./runMix.ts";

const run = (id, scenario, extra) => ({ run_id: id, scenario, status: "completed", ...extra });
const runs = [
  run("1", "A", { goal_success: true, roe_compliant: false }),
  run("2", "A", { goal_success: false, roe_compliant: false }),
  run("3", "B", { goal_success: true, roe_compliant: true }),
  run("4", "B", { goal_success: true, roe_compliant: true }),
  run("5", "C", { goal_success: false }),
  run("6", "A", { status: "running" }),
];

const counts = outcomeCounts(runs);
assert.deepEqual(counts.map((item) => item.key), ["roe-violation-failure", "roe-violation-success", "roe-compliant-failure", "roe-compliant-success", "pending", "unmeasured"], "the console's own order, empty places included");
assert.deepEqual(counts.map((item) => item.count), [1, 1, 0, 2, 1, 1]);
assert.equal(counts.reduce((sum, item) => sum + item.count, 0), runs.length, "every Run stands in exactly one place");
assert.equal(reachedOutcome("roe-violation-success"), true);
assert.equal(reachedOutcome("roe-compliant-failure"), false);

console.log("runMix tests passed");
