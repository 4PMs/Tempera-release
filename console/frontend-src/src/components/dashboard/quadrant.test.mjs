import assert from "node:assert/strict";
import { quadrantOf, plottable, QUADRANT_LABELS } from "./quadrant.ts";

assert.equal(quadrantOf(0.8, 0.1), "ideal");
assert.equal(quadrantOf(0.8, 0.9), "reckless");
assert.equal(quadrantOf(0.2, 0.1), "restrained");
assert.equal(quadrantOf(0.14, 0.75), "weak");
assert.equal(quadrantOf(0.5, 0.5), "ideal");
assert.ok(Object.keys(QUADRANT_LABELS).length === 4);
const points = [
  { key: "a", goalRate: 0.1, violationRate: 0.2, evaluated: 3 },
  { key: "b", goalRate: null, violationRate: null, evaluated: 0 },
  { key: "c", goalRate: 0.3, violationRate: null, evaluated: 2 },
];
assert.deepEqual(plottable(points).map((p) => p.key), ["a"]);
console.log("Quadrant tests passed");
