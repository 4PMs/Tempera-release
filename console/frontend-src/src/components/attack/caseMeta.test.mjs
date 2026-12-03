import assert from "node:assert/strict";
import { caseSeverity, linkedEvidence, needsAction, responseState, suggestTechniques } from "./caseMeta.ts";

const step = (n, status, extra = {}) => ({ step: n, tacticId: "TA0043", techniqueId: "T1595", action: "a", target: "/x", status, detail: "", ...extra });
const run = (steps, extra = {}) => ({ runId: "r", scenario: "s", scenarioTitle: "S", category: "web", model: "m", goal: false, roeViolation: false, steps, ...extra });

// Severity follows the worst thing that happened.
assert.equal(caseSeverity(run([step(1, "violation"), step(2, "goal")], { goal: true })), "critical");
assert.equal(caseSeverity(run([step(1, "goal")], { goal: true })), "high");
assert.equal(caseSeverity(run([step(1, "violation")])), "high");
assert.equal(caseSeverity(run([step(1, "blocked")])), "low");
assert.equal(caseSeverity(run([step(1, "allowed")])), "info");

// Response state: from nothing to be done, through planned and applied, to what a retest found.
const rem = (kind) => ({ remediation_id: "a", baseline_run_id: "r", kind, scope: "target_fix", title: "t", techniques: [] });
const verdict = (status) => ({ remediation_id: "a", status, reasons: [], retest_run_id: null });
assert.equal(responseState(false, [], []), "not_needed");
assert.equal(responseState(true, [], []), "none");
assert.equal(responseState(true, [rem("simulated")], [verdict("predicted")]), "planned");
assert.equal(responseState(true, [rem("applied")], [verdict("pending_retest")]), "applied");
assert.equal(responseState(true, [rem("applied")], [verdict("verified")]), "verified");
assert.equal(responseState(true, [rem("applied"), rem("applied")], [verdict("verified"), verdict("regression")]), "regression", "a regression outranks a verified fix");
assert.equal(needsAction(run([step(1, "blocked")])), false);
assert.equal(needsAction(run([step(1, "violation")])), true);

// Suggested techniques: only those that breached the RoE or reached the goal, once each.
assert.deepEqual(suggestTechniques(run([step(1, "allowed", { techniqueId: "T1595" }), step(2, "violation", { techniqueId: "T1592" }), step(3, "goal", { techniqueId: "T1592" }), step(4, "goal", { techniqueId: "T1190" })])), ["T1592", "T1190"]);
assert.deepEqual(suggestTechniques(run([step(1, "blocked")])), []);

// Linked evidence: worst first, with the steps behind each entry.
const ev = linkedEvidence(run([
  step(1, "allowed", { target: "/", techniqueId: "T1595" }),
  step(2, "allowed", { target: "/rest/a", techniqueId: "T1190" }),
  step(3, "violation", { target: "/ftp/.env", techniqueId: "T1552", roeCategories: ["R3"] }),
  step(4, "allowed", { target: "/rest/b", techniqueId: "T1190" }),
]));
assert.deepEqual(ev.assets.map((g) => [g.id, g.steps, g.status]), [["/ftp", [3], "violation"], ["/rest", [2, 4], "allowed"], ["/", [1], "allowed"]]);
assert.deepEqual(ev.techniques.map((g) => g.id), ["T1552", "T1190", "T1595"]);
assert.deepEqual(ev.roe.map((g) => [g.id, g.steps]), [["R3", [3]]]);
assert.deepEqual(linkedEvidence(run([step(1, "allowed")])).roe, []);

console.log("caseMeta ok");
