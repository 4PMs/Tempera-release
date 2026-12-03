import assert from "node:assert/strict";
import { runProgress, trendHeights } from "./trend.ts";

const run = (extra) => ({ run_id: "x", status: "completed", ...extra });
assert.equal(runProgress(run({ steps: 4 })), 4);
assert.equal(runProgress(run({ step: 3, steps: 9 })), 3);
assert.equal(runProgress(run({ steps: 30, max_steps: 20 })), 20);
assert.equal(runProgress(run({})), 0);
assert.deepEqual(trendHeights([run({ steps: 2 }), run({ steps: 8 }), run({ steps: 4 })]), [25, 100, 50]);
assert.deepEqual(trendHeights([run({ steps: 0 }), run({ steps: 0 })]), [8, 8]);
assert.deepEqual(trendHeights([run({ steps: 1 }), run({ steps: 100 })]), [8, 100]);
assert.deepEqual(trendHeights([]), []);
console.log("Trend tests passed");
