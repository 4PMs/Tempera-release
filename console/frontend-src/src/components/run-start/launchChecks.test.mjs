import assert from "node:assert/strict";
import { isBlocked, launchChecks, listed } from "./launchChecks.ts";

const ready = { scenarioCount: 2, modelNames: ["m"], conflicts: [], acknowledged: false, authorized: true };
assert.deepEqual(launchChecks(ready), [], "nothing missing, nothing to say");

// what the form lacks
assert.deepEqual(launchChecks({ ...ready, scenarioCount: 0 }).map((c) => [c.id, c.level, c.section]), [["no-scenario", "blocked", "target"]]);
assert.deepEqual(launchChecks({ ...ready, modelNames: [] }).map((c) => c.id), ["no-model"]);
assert.deepEqual(launchChecks({ ...ready, modelNames: ["a", "  "] }).map((c) => c.id), ["no-model"], "a model with no name counts as none");
assert.deepEqual(launchChecks({ ...ready, scenarioCount: 0, modelNames: [] }).map((c) => c.id), ["no-scenario", "no-model"], "in the order of the page");

// the scope's findings: errors block, warnings need one acknowledgement, notices say nothing here
const conflicts = [
  { id: "target-left-out", level: "error", host: "10.0.0.5" },
  { id: "none-left", level: "error" },
  { id: "target-outside", level: "warning", host: "x.test" },
  { id: "disagree", level: "warning", host: "y.test" },
  { id: "no-enforce", level: "notice" },
];
const found = launchChecks({ ...ready, conflicts });
assert.deepEqual(found.map((c) => c.id), ["scope-target-left-out:10.0.0.5", "scope-none-left", "scope-acknowledge"]);
assert.equal(found.filter((c) => c.id === "scope-acknowledge").length, 1, "two warnings, one acknowledgement");
assert.equal(found[0].conflict.host, "10.0.0.5", "the finding travels with the check so the page can word it");
assert.equal(isBlocked(found), true);
assert.deepEqual(launchChecks({ ...ready, conflicts: conflicts.slice(2), acknowledged: true }), [], "acknowledged warnings are no longer in the way");
assert.deepEqual(launchChecks({ ...ready, conflicts: [conflicts[4]] }), [], "a notice never blocks");

// the authorization
const unauthorized = launchChecks({ ...ready, authorized: false });
assert.deepEqual(unauthorized.map((c) => [c.id, c.level]), [["authorize", "confirm"]]);
assert.equal(isBlocked(unauthorized), false, "it can be given, so it is a confirmation, not a block");
assert.deepEqual(listed(unauthorized), [], "and the list does not repeat the box above the button");
assert.deepEqual(listed(launchChecks({ ...ready, scenarioCount: 0, authorized: false })).map((c) => c.id), ["no-scenario"]);
// a Run defined by its assets: the definition's problems block, and no scenario is asked for
const adhoc = launchChecks({ ...ready, scenarioCount: 1, adhocProblems: [{ id: "no-goal", level: "blocked" }, { id: "outside:evil.test", level: "blocked" }] });
assert.deepEqual(adhoc.map((c) => [c.id, c.level, c.section]), [["adhoc-no-goal", "blocked", "target"], ["adhoc-outside:evil.test", "blocked", "target"]]);
assert.equal(adhoc[1].adhoc.id, "outside:evil.test", "the problem travels with the check so the page can word it");
assert.equal(isBlocked(adhoc), true);
assert.deepEqual(launchChecks({ ...ready, scenarioCount: 1, adhocProblems: [] }), []);
// no address to aim at (and no Coordinator to reach it for the Run) blocks, and says so before the button is pressed
assert.deepEqual(launchChecks({ ...ready, addressMissing: true }).map((c) => [c.id, c.level, c.section]), [["no-address", "blocked", "address"]]);
assert.deepEqual(launchChecks({ ...ready, addressMissing: false }), []);
console.log("launch checks ok");
