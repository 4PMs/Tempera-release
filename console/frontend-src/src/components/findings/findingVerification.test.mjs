import assert from "node:assert/strict";
import { aggregateVerification, hasVerification, verificationText } from "./findingVerification.ts";

assert.deepEqual(verificationText(null).parts, [], "no record reads as empty parts, never as a verdict");
assert.deepEqual(verificationText({ runs: 3, with_results: 1, findings: 0 }).parts, []);
assert.equal(verificationText({ runs: 3, with_results: 1, findings: 0 }).withResults, 1);

const mixed = verificationText({ runs: 4, with_results: 4, findings: 3, verified: 2, refuted: 1, not_verified: 0 });
assert.deepEqual(mixed.parts, [{ label: "독립 검증됨", n: 2 }, { label: "반박됨", n: 1 }], "verdicts with a zero count are left out, in a fixed order");
assert.equal(mixed.runs, 4);

assert.equal(hasVerification([{}, { verification: null }, { verification: { runs: 1, with_results: 1, findings: 0 } }]), false);
assert.equal(hasVerification([{}, { verification: { runs: 1, with_results: 1, findings: 2, verified: 2 } }]), true);

assert.equal(aggregateVerification([]).matchRate, null, "no items is no record, not 0%");
assert.equal(aggregateVerification([{ verification: { runs: 1, with_results: 1, findings: 1, inconclusive: 1 } }]).matchRate, null, "inconclusive alone is not a verdict");
const agg = aggregateVerification([
  { verification: { runs: 4, with_results: 4, findings: 3, verified: 2, refuted: 1 } },
  { verification: { runs: 2, with_results: 2, findings: 1, verified: 1 } },
  { verification: null },
]);
assert.equal(agg.matchRate, 75, "3 verified of 4 verdicts");
assert.equal(agg.verified, 3);
assert.equal(agg.refuted, 1);
console.log("finding verification tests passed");
