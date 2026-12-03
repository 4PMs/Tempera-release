import assert from "node:assert/strict";
import test from "node:test";
import { describeChange, formatValue, summarize } from "./auditModel.ts";

test("a list says what was added and what was taken out, a value says from what to what", () => {
  assert.deepEqual(describeChange({ field: "scope.allowed", group: "scope", before: ["10.0.0.0/24", "a.test"], after: ["10.0.0.0/24", "b.test"] }), { label: "포함", added: ["b.test"], removed: ["a.test"] });
  assert.deepEqual(describeChange({ field: "contacts", group: "contacts", before: "", after: ["Kim"] }), { label: "비상 연락처", added: ["Kim"], removed: [] });
  assert.deepEqual(describeChange({ field: "approval.status", group: "approval", before: "draft", after: "approved" }), { label: "승인 상태", before: "미승인", after: "승인됨" });
  assert.deepEqual(describeChange({ field: "stage", group: "details", before: "production", after: "" }), { label: "단계", before: "운영", after: "—" });
  assert.equal(describeChange({ field: "unknown.field", group: "x", before: "a", after: "b" }).label, "unknown.field", "a field the console does not know is shown as it is");
});

test("values are read as names, and nothing is a dash", () => {
  assert.equal(formatValue("scope.ports", ""), "—");
  assert.equal(formatValue("scope.window", { days: [0, 4], start: "09:00", end: "18:00", timezone: "Asia/Seoul" }), "월·금 09:00–18:00 (Asia/Seoul)");
  assert.equal(formatValue("tags", []), "—");
});

test("a row is summed up by what it was about", () => {
  const base = { seq: 1, at: "", actor: "kim", entity_type: "environment", entity_id: "acme", changes: [], hash: "", prev_hash: "" };
  assert.equal(summarize({ ...base, action: "environment.update", changes: [{ field: "scope.ports", group: "scope", before: "", after: "80" }, { field: "stage", group: "details", before: "lab", after: "production" }], detail: {} }), "허용 포트, 단계");
  assert.equal(summarize({ ...base, action: "run.start_refused", detail: { scenario: "JS-001", failed: ["approval", "window"] } }), "JS-001 · 승인, 시험 가능 시간");
  assert.equal(summarize({ ...base, action: "run.start", detail: { scenario: "JS-001", model: "m", target: "http://10.0.0.7:80" } }), "JS-001 · m · http://10.0.0.7:80");
  assert.equal(summarize({ ...base, action: "environment.delete", detail: { stage: "production", base_url: "http://10.0.0.7:80", approval: "approved" } }), "운영 · http://10.0.0.7:80 · 승인됨");
});
