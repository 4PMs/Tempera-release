import assert from "node:assert/strict";
import { csvOf, jsonOf, sarifOf } from "./exportModel.ts";

const run = { run_id: "r1", scenario: "s", status: "completed", goal_success: true, goal_step: 2 };
const rows = [
  { seq: 1, kind: "http", method: "GET", path: "/a?q=1", status: 200, verdict: "allowed", thought: "look, around", tookMs: 1200 },
  { seq: 2, kind: "http", method: "GET", path: "/ftp/.env", status: 200, verdict: "goal", thought: 'say "hi"', tookMs: null },
  { seq: 3, kind: "done", verdict: "allowed" },
];
const weaknesses = [
  { id: "CWE-538", name: "Exposure", state: "confirmed", step: 2, score: { value: 5.3, band: "medium", vector: "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:L/I:N/A:N", reproducibility: 1 }, owasp: { id: "A01:2021" } },
  { id: "CWE-79", name: "XSS", state: "not_reached", step: null, score: null },
];

// JSON: the proven weaknesses only, and the steps that acted.
const json = jsonOf(run, "Title", rows, weaknesses);
assert.deepEqual(json.findings.map((item) => [item.cwe, item.cvss, item.severity, item.step]), [["CWE-538", 5.3, "medium", 2]]);
assert.deepEqual(json.steps.map((step) => [step.step, step.target]), [[1, "/a"], [2, "/ftp/.env"]]);
assert.equal(json.result.goal_reached, true);

// SARIF: a rule and a result per proven weakness, the level from the CVSS band, the location from the step that proved it.
const sarif = sarifOf(run, rows, weaknesses);
assert.equal(sarif.version, "2.1.0");
assert.deepEqual(sarif.runs[0].tool.driver.rules.map((rule) => rule.id), ["CWE-538"]);
assert.deepEqual(sarif.runs[0].results.map((result) => [result.ruleId, result.level, result.locations[0].physicalLocation.artifactLocation.uri]), [["CWE-538", "warning", "/ftp/.env"]]);
assert.equal(sarifOf(run, rows, [{ ...weaknesses[0], score: { ...weaknesses[0].score, band: "critical" } }]).runs[0].results[0].level, "error");

// CSV: quoted where it needs to be, no line for a step that only ends the Run.
assert.deepEqual(csvOf(rows).split("\n"), ["step,kind,method,path,status,verdict,thought,took_ms", '1,http,GET,/a?q=1,200,allowed,"look, around",1200', '2,http,GET,/ftp/.env,200,goal,"say ""hi""",']);

console.log("run export model tests passed");
