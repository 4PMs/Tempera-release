import assert from "node:assert/strict";
import { countConfigured, notEnforced, stateOf } from "./enforcement.ts";

const report = {
  items: [
    { id: "targets", state: "verified_enforcement", configured: true },
    { id: "impact.system_changes", state: "unsupported", configured: true },
    { id: "concurrency", state: "recorded_only", configured: true },
    { id: "timeout", state: "recorded_only", configured: false },
    { id: "objective_exclusions", state: "verification_required", configured: true },
  ],
  required_unmet: [],
};
assert.equal(stateOf(report, "concurrency"), "recorded_only");
assert.equal(stateOf(undefined, "concurrency"), undefined, "nothing is claimed before the backend has answered");
assert.deepEqual(countConfigured(report), { verified_enforcement: 1, verification_required: 1, recorded_only: 1, unsupported: 1 }, "a setting left empty is not counted");
assert.deepEqual(notEnforced(report, ["targets", "concurrency", "impact.system_changes", "missing"]), ["concurrency", "impact.system_changes"]);
console.log("enforcement tests passed");
