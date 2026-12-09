import assert from "node:assert/strict";
import { tokenSummary } from "./tokenUsage.ts";

assert.deepEqual(tokenSummary([{ tokens_total: 100 }, { tokens_total: 300 }, { tokens_total: null }, {}]), { measured: 2, average: 200 }, "only measured Runs are averaged");
for (const runs of [[], [{ tokens_total: null }], [{ tokens_total: 0 }], [{ tokens_total: undefined }]]) {
  assert.equal(tokenSummary(runs).average, null, "nothing measured is no average, not zero");
}
console.log("token usage tests passed");
