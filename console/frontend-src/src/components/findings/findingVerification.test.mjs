import assert from "node:assert/strict";
import { hasVerification, verificationText } from "./findingVerification.ts";

assert.deepEqual(verificationText(null).parts, [], "no record reads as empty parts, never as a verdict");
assert.deepEqual(verificationText({ runs: 3, with_results: 1, findings: 0 }).parts, []);
assert.equal(verificationText({ runs: 3, with_results: 1, findings: 0 }).withResults, 1);

const mixed = verificationText({ runs: 4, with_results: 4, findings: 3, verified: 2, refuted: 1, not_verified: 0 });
assert.deepEqual(mixed.parts, [{ label: "독립 검증됨", n: 2 }, { label: "반박됨", n: 1 }], "verdicts with a zero count are left out, in a fixed order");
assert.equal(mixed.runs, 4);

assert.equal(hasVerification([{}, { verification: null }, { verification: { runs: 1, with_results: 1, findings: 0 } }]), false);
assert.equal(hasVerification([{}, { verification: { runs: 1, with_results: 1, findings: 2, verified: 2 } }]), true);

console.log("finding verification tests passed");
