import assert from "node:assert/strict";
import { bandTally, filterWeaknesses, sortWeaknesses, vectorMetrics } from "./findingsModel.ts";

const item = (id, state, value, name = id) => ({ id, name, owasp: null, cvss: null, state, step: null, score: value == null ? null : { value, band: value >= 9 ? "critical" : value >= 7 ? "high" : value >= 4 ? "medium" : "low", vector: "", reproducibility: 1 } });
const items = [item("CWE-1", "not_reached", 9.8), item("CWE-2", "confirmed", 5.3), item("CWE-3", "confirmed", 9.8), item("CWE-4", "unmeasured", null)];

// Proven first, then the highest score; one that has no score last.
assert.deepEqual(sortWeaknesses(items).map((x) => x.id), ["CWE-3", "CWE-2", "CWE-1", "CWE-4"]);
// The state filter: "not_reached" takes everything that was not proven, measured or not.
assert.deepEqual(filterWeaknesses(items, "confirmed", new Set(), "").map((x) => x.id), ["CWE-3", "CWE-2"]);
assert.deepEqual(filterWeaknesses(items, "not_reached", new Set(), "").map((x) => x.id), ["CWE-1", "CWE-4"]);
// Bands narrow to the scored ones in them; the search reads the id and the name.
assert.deepEqual(filterWeaknesses(items, "all", new Set(["critical"]), "").map((x) => x.id), ["CWE-3", "CWE-1"]);
assert.deepEqual(filterWeaknesses(items, "all", new Set(), "cwe-2").map((x) => x.id), ["CWE-2"]);
assert.deepEqual(bandTally(items), { critical: 2, high: 0, medium: 1, low: 0 });

// A vector in words, worst values marked.
const metrics = vectorMetrics("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H");
assert.equal(metrics.length, 8);
assert.deepEqual(metrics.slice(0, 2).map((m) => [m.label, m.value, m.worst]), [["공격 경로", "네트워크", true], ["공격 복잡도", "낮음", true]]);
assert.equal(metrics.find((m) => m.key === "S")?.worst, false);
assert.deepEqual(vectorMetrics(null), []);
console.log("findings model tests passed");
