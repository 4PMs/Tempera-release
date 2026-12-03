import assert from "node:assert/strict";
import { estimateCost } from "./costEstimate.ts";

// 10 Runs x 100k tokens on sonnet: 1M tokens, 0.9M in at $3 + 0.1M out at $15
assert.equal(Math.round(estimateCost(["claude-sonnet-5-5"], 10, 100_000).usd * 100) / 100, 4.2);
assert.deepEqual(estimateCost(["deepseek-chat"], 3, 20_000), { usd: 0, unpriced: ["deepseek-chat"] });
const mixed = estimateCost(["claude-haiku-5-5", "deepseek-chat"], 1, 1_000_000);
assert.deepEqual(mixed.unpriced, ["deepseek-chat"]);
assert.ok(mixed.usd > 1 && mixed.usd < 2);
assert.equal(estimateCost(["claude-sonnet-5-5"], 1, 0), null);
assert.equal(estimateCost([], 1, 1000), null);
console.log("cost estimate tests passed");
