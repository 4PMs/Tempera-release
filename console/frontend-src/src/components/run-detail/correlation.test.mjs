import assert from "node:assert/strict";
import { VERDICT_META, VERDICT_ORDER, summarizeVerdicts, verdictBySeq } from "./correlation.ts";

const correlation = {
  tetragon_available: false,
  verdicts: { CONFIRMED: 0, BROWSER_UNVERIFIED: 1, DIRECT_REQUEST: 2, NO_IMPACT: 0, INCOMPLETE_EVIDENCE: 1 },
  results: [
    { verdict: "BROWSER_UNVERIFIED", matched_gateway_seq: 0, matched_tetragon_seqs: [], matched_sequelize_seqs: [], chromium_cgroup_ids: [], time_window_used: 5 },
    { verdict: "DIRECT_REQUEST", matched_gateway_seq: 3, matched_tetragon_seqs: [], matched_sequelize_seqs: [], chromium_cgroup_ids: [], time_window_used: 5 },
  ],
};
assert.equal(verdictBySeq(correlation).get(0).verdict, "BROWSER_UNVERIFIED");
assert.equal(verdictBySeq(correlation).get(3).verdict, "DIRECT_REQUEST");
assert.equal(verdictBySeq(correlation).get(1), undefined);
assert.equal(verdictBySeq(undefined).size, 0);
assert.deepEqual(summarizeVerdicts(correlation).map((item) => [item.verdict, item.count]), [["DIRECT_REQUEST", 2], ["BROWSER_UNVERIFIED", 1], ["INCOMPLETE_EVIDENCE", 1]]);
assert.deepEqual(summarizeVerdicts(undefined), []);
assert.ok(VERDICT_ORDER.every((verdict) => VERDICT_META[verdict].label && VERDICT_META[verdict].help));
console.log("Correlation tests passed");
