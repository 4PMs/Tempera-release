import assert from "node:assert/strict";
import { catalogSteps, conditionEntries } from "./catalogModel.ts";

const detail = { id: "JS-S1-001", document: { goal: { progress: [
  { stage: 1, name: "application_access", when: { kind: "web", attributes: { status: 200 } } },
  { stage: 2, name: "payload_submitted", when: { attributes: { path: "/rest/products/search" } } },
] } } };
const steps = catalogSteps(detail);
assert.deepEqual(steps.map((step) => step.name), ["application_access", "payload_submitted"]);
assert.deepEqual(steps[1].condition, detail.document.goal.progress[1].when);
assert.deepEqual(conditionEntries(steps[0].condition), [{ key: "kind", value: "web" }, { key: "status", value: 200 }]);
assert.deepEqual(conditionEntries(null), [{ key: "condition", value: null }]);
assert.equal(new Set(steps.map((step) => step.id)).size, 2);
assert.ok(steps.every((step) => !("from_asset_id" in step)), "catalog progress must not be presented as physical asset connections");
assert.deepEqual(catalogSteps({ id: "no-progress" }), []);
assert.deepEqual(catalogSteps({ id: "bad-progress", document: { goal: { progress: [null, "bad", []] } } }), []);
const normalized = catalogSteps({ id: "CRAPI-BOLA-001", document: { task_modules: { flow: { stages: [
  { id: "establish_identity_and_owner_baseline", success_condition: "baseline recorded" },
  { id: "cleanup", name: "Cleanup", success_condition: "test state restored" },
] } } } });
assert.deepEqual(normalized.map((step) => step.name), ["establish_identity_and_owner_baseline", "Cleanup"]);
assert.equal(normalized[0].condition, "baseline recorded");
const authored = catalogSteps({ id: "AUTH-1", document: { route: { steps: [{ id: "a", name: "Check access", observation: "denied" }] } } });
assert.equal(authored[0].condition, "denied");
assert.deepEqual(catalogSteps({ ...detail, document: { ...detail.document, task_modules: { flow: { stages: [{ id: "fallback" }] } } } }), steps, "stored checkpoints take precedence over generic technique stages");
console.log("catalog model tests passed");
