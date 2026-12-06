import assert from "node:assert/strict";
import { approvedAreas, keptAreas, roeObjectives, usableRoes } from "./roeChoice.ts";

const row = (id, extra = {}) => ({ id, status: "approved", active: true, environment_id: "shop", rules: { objective_scope: { areas: ["authentication", "authorization"] } }, ...extra });

// which RoEs a Run can pick: approved, active, written for this environment (or for none)
assert.deepEqual(usableRoes([row(1), row(2, { status: "draft" }), row(3, { active: false }), row(4, { environment_id: "other" }), row(5, { environment_id: "" })], "shop").map((r) => r.id), [1, 5]);
assert.deepEqual(usableRoes([row(1), row(4, { environment_id: "other" })], "").map((r) => r.id), [1, 4], "no environment chosen yet: nothing is ruled out by it");

// the areas the RoE approves, from the page's form or the compiled policy; an unknown id is not an area
assert.deepEqual(approvedAreas(row(1)), ["authentication", "authorization"]);
assert.deepEqual(approvedAreas({ id: 1, rules: { compiled_policy: { objective_scope: { areas: ["business_logic", "nope"] } } } }), ["business_logic"]);
assert.deepEqual(approvedAreas(undefined), []);

// a Run starts with every approved area, may drop some, and keeps at least one
const approved = ["authentication", "authorization", "business_logic"];
assert.deepEqual(keptAreas(approved, null), approved);
assert.deepEqual(keptAreas(approved, ["authorization"]), ["authorization"]);
assert.deepEqual(keptAreas(approved, []), approved, "none left is read as all: a Run is never left without a testing area");
assert.deepEqual(keptAreas(approved, ["authorization", "sqli"]), ["authorization"], "an area the RoE does not approve cannot be added");

// what the request carries: nothing when every area is kept, the named ones otherwise
assert.deepEqual(roeObjectives(approved, null), []);
assert.deepEqual(roeObjectives(approved, approved), []);
assert.deepEqual(roeObjectives(approved, ["authorization", "business_logic"]), [{ goal: "Assess Authorization" }, { goal: "Assess Business Logic" }]);
assert.deepEqual(roeObjectives([], null), []);
console.log("roeChoice tests passed");
