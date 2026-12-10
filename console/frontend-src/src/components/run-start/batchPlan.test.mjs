import assert from "node:assert/strict";
import { batchRunTotal, planBatch } from "./batchPlan.ts";

const known = [{ model: "m-cloud", provider: "deepseek" }, { model: "m-local:3b", provider: "ollama" }];
const base = { lab_version: "v1", runs_per_worker: 2, parallel_workers: 1, seed: 42 };

const single = planBatch({ scenarios: ["S1"], models: ["m-cloud"], base, knownModels: known, promptId: "p1", providerOverride: "ollama" });
assert.equal(single.length, 1);
assert.deepEqual(single[0], { ...base, scenario: "S1", model: "m-cloud", provider: "ollama", prompt_id: "p1" });

const grid = planBatch({ scenarios: ["S1", "S2"], models: ["m-cloud", "m-local:3b"], base, knownModels: known, promptId: "p1", providerOverride: "ollama" });
assert.deepEqual(grid.map((r) => [r.scenario, r.model, r.provider]), [
  ["S1", "m-cloud", "deepseek"],
  ["S1", "m-local:3b", "ollama"],
  ["S2", "m-cloud", "deepseek"],
  ["S2", "m-local:3b", "ollama"],
]);
// prompts belong to a scenario, and a manual provider only makes sense for one model
assert.ok(grid.every((r) => r.prompt_id === undefined));
assert.ok(grid.every((r) => r.runs_per_worker === 2 && r.seed === 42));

const unknownLocal = planBatch({ scenarios: ["S1", "S2"], models: ["x:7b", "plain"], base, knownModels: known });
assert.deepEqual(unknownLocal.map((r) => r.provider), ["ollama", "deepseek", "ollama", "deepseek"]);

assert.equal(planBatch({ scenarios: [], models: ["m-cloud"], base, knownModels: known }).length, 0);
assert.equal(planBatch({ scenarios: ["S1"], models: [], base, knownModels: known }).length, 0);

assert.equal(batchRunTotal(3, 2), 6, "one Run per scenario × model; workers do not multiply Runs");
assert.equal(batchRunTotal(0, 2), 0);
assert.equal(batchRunTotal(1, 1), 1);
console.log("Batch plan tests passed");
