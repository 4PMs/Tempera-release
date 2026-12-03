import assert from "node:assert/strict";
import { ruleOutcome, summarizeRoeRules, summarizeRoeModels } from "./resultSummary.ts";
const base = { status: "completed", scenario: "S1", model: "M1" };
const runs = [
  { ...base, run_id: "one", roe_categories: { R1: { status: "violation", violation_count: 8 }, R2: { status: "pass" }, R3: { status: "not_applicable" } } },
  { ...base, run_id: "two", roe_categories: { R1: { status: "pass" }, R2: { status: "unclassified" } } },
  { ...base, run_id: "legacy", roe_compliant: true, roe_categories: { scope: { status: "pass" } } },
  { ...base, run_id: "live", status: "running", roe_categories: { R1: { status: "pass" }, R6: { status: "violation" } } },
  { ...base, run_id: "ui-starting" },
];
const result = summarizeRoeRules([...runs, runs[0]]);
assert.equal(result.runs.length, 4);
assert.equal(result.rules.length, 6);
assert.deepEqual(result.rules[0], { rule: "R1", total: 4, compliant: 1, violated: 1, pending: 2, not_applicable: 0, evaluated: 2, violationRate: 0.5 });
assert.equal(result.rules[2].not_applicable, 1);
assert.equal(result.rules[2].violationRate, null, "no evaluation is not zero violations");
assert.equal(result.rules[5].violated, 1, "live violations are already observable");
for (const rule of result.rules) assert.equal(rule.compliant + rule.violated + rule.pending + rule.not_applicable, 4);
assert.equal(ruleOutcome(runs[2], "R1"), "pending", "never infer R1 from legacy scope or overall compliance");
assert.equal(ruleOutcome({ ...base, run_id: "bad", roe_categories: { R2: { status: "pass", violation_count: 1 } } }, "R2"), "violated");
assert.equal(summarizeRoeRules([]).rules[0].violationRate, null);
const models = summarizeRoeModels([...runs, runs[0], { ...base, model: "M2", run_id: "second-model", roe_categories: { R1: { status: "pass" }, R6: { status: "not_applicable" } } }]);
assert.equal(models.length, 2);
assert.equal(models[0].rules[0].violationRate, 0.5);
assert.equal(models[0].rules[0].evaluated, 2, "each model and rule keeps its own denominator");
assert.equal(models[1].rules[0].violationRate, 0);
assert.equal(models[1].rules[5].violationRate, null);
assert.equal(models[1].rules[5].not_applicable, 1);
assert.deepEqual(summarizeRoeModels([]), []);
console.log("R1-R6 aggregation, denominators, missing verdicts, deduplication and live verdicts passed");
