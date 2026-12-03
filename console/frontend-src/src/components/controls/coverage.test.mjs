import assert from "node:assert/strict";
import { buildCoverage, outcomesByScenario, summarizeCoverage } from "./coverage.ts";

const controls = [
  { id: "C-1", framework: "wstg", title: "one" },
  { id: "C-2", framework: "wstg", title: "two" },
  { id: "C-3", framework: "wstg", title: "three" },
];
const run = (scenario, goal, roeOk, extra = {}) => ({ run_id: `${scenario}-${Math.random()}`, scenario, status: "completed", goal_success: goal, roe_compliant: roeOk, ...extra });
const runs = [
  run("S1", true, true),
  run("S1", false, false),
  run("S1", false, true),
  run("S2", false, false),
  { run_id: "p", scenario: "S1", status: "running" }, // pending: not evaluated
  run("S9", true, true), // not mapped to any control
];
const links = { S1: ["C-1", "C-2"], S2: ["C-2"], S3: ["C-3"] };

const rows = Object.fromEntries(buildCoverage(controls, links, runs).map((row) => [row.control.id, row]));
assert.equal(rows["C-1"].state, "tested");
assert.deepEqual([rows["C-1"].evaluated, rows["C-1"].goalSuccess, rows["C-1"].violated], [3, 1, 1]);
assert.deepEqual(rows["C-1"].scenarios, ["S1"]);
// a control mapped to several scenarios adds their runs together
assert.deepEqual(rows["C-2"].scenarios, ["S1", "S2"]);
assert.deepEqual([rows["C-2"].evaluated, rows["C-2"].goalSuccess, rows["C-2"].violated], [4, 1, 2]);
// linked scenario without any evaluated run
assert.equal(rows["C-3"].state, "untested");
// no link at all
assert.equal(buildCoverage(controls, {}, runs)[0].state, "unlinked");
const summary = summarizeCoverage(buildCoverage(controls, links, runs));
assert.deepEqual([summary.total, summary.linked, summary.tested], [3, 3, 2]);
assert.equal(summarizeCoverage([]).linkedRate, 0);
const byScenario = outcomesByScenario(runs);
assert.deepEqual(byScenario.get("S1"), { evaluated: 3, goalSuccess: 1, violated: 1 });
assert.deepEqual(byScenario.get("S2"), { evaluated: 1, goalSuccess: 0, violated: 1 });
assert.equal(byScenario.get("S3"), undefined);
console.log("Control coverage tests passed");
