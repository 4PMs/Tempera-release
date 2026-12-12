import assert from "node:assert/strict";
import { maxSeverity, severityBucketOf, severityCounts, SEVERITY_BUCKET_ORDER } from "./severityOutcome.ts";

const run = (id, extra) => ({ run_id: id, status: "completed", ...extra });
const withFindings = (...severities) => ({ assessment: { conclusion: "finding_confirmed", findings: severities.map((severity) => ({ severity })) } });

assert.equal(maxSeverity(run("a")), null, "no assessment at all");
assert.equal(maxSeverity(run("b", { assessment: { conclusion: "no_finding", findings: [] } })), null);
assert.equal(maxSeverity(run("c", withFindings("low"))), "low");
assert.equal(maxSeverity(run("d", withFindings("low", "critical", "high"))), "critical", "the worst of several findings wins");
assert.equal(maxSeverity(run("e", withFindings("medium", undefined))), "medium", "an entry with no severity is ignored, not treated as worse");

assert.equal(severityBucketOf(run("f", { status: "running" })), "pending", "not finished yet");
assert.equal(severityBucketOf(run("g", { status: "completed" })), "none", "finished with nothing reported");
assert.equal(severityBucketOf(run("h", { status: "completed", ...withFindings("high") })), "high");

const counts = severityCounts([
  run("1", withFindings("critical")),
  run("2", withFindings("critical")),
  run("3", withFindings("low")),
  run("4", { status: "running" }),
]);
assert.deepEqual(counts.map((item) => item.key), SEVERITY_BUCKET_ORDER, "every bucket is listed, empty ones included");
assert.deepEqual(Object.fromEntries(counts.map((item) => [item.key, item.count])), { critical: 2, high: 0, medium: 0, low: 1, none: 0, pending: 1 });

console.log("severity outcome tests passed");
