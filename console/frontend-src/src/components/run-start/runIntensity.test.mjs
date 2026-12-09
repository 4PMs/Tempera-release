import assert from "node:assert/strict";
import { INTENSITIES, intensityOf } from "./runIntensity.ts";

assert.deepEqual(INTENSITIES.map((level) => level.id), ["quick", "standard", "deep", "auto"]);
for (const level of INTENSITIES) assert.equal(intensityOf(level.maxSteps, level.budget, level.timeout), level.id);
// the form's own defaults are the standard level
assert.equal(intensityOf("", "20000", ""), "standard");
assert.equal(intensityOf(" 20 ", "10000", "60"), "quick");
assert.equal(intensityOf("20", "10000", "61"), "custom");
assert.equal(intensityOf("", "", ""), "auto");
console.log("run intensity tests passed");
