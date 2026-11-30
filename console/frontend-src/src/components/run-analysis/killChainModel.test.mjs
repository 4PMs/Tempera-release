import assert from "node:assert/strict";
import { buildTimeline, offsetLabel, tacticOf } from "./killChainModel.ts";

assert.equal(tacticOf("T1190"), "TA0001", "exploit public-facing application is initial access");
assert.equal(tacticOf("T1595.003"), "TA0043", "a sub-technique takes its parent's tactic (reconnaissance)");
assert.equal(tacticOf(undefined), null);
assert.equal(tacticOf("T9999"), null, "an unknown technique has no tactic");

const row = (seq, verdict, id) => ({ seq, verdict, technique: id ? { id } : undefined });
const t = buildTimeline([row(0, "allowed", "T1595.003"), row(1, "allowed", undefined), row(2, "blocked", "T1190"), row(3, "goal", "T1005")], (id) => id, "no technique");
assert.deepEqual(t.lanes.map((lane) => lane.id), ["TA0043", "TA0001", "TA0009", "none"], "lines follow the kill chain, steps without a technique are last");
assert.deepEqual(t.marks.map((mark) => [mark.seq, mark.index, mark.lane, mark.verdict]), [[0, 0, "TA0043", "allowed"], [1, 1, "none", "allowed"], [2, 2, "TA0001", "blocked"], [3, 3, "TA0009", "goal"]]);
assert.deepEqual(buildTimeline([], (id) => id, "x"), { lanes: [], marks: [], by: "tactic" });
assert.equal(t.by, "tactic");

// a Run that recorded no technique is laid out by where the agent acted
const plain = (seq, path) => ({ seq, verdict: "allowed", kind: "http", method: "GET", path });
const byPlace = buildTimeline([plain(0, "/api/Users/2"), plain(1, "/rest/basket/3"), plain(2, "/api/Users/9")], (id) => id, "none");
assert.equal(byPlace.by, "target");
assert.equal(byPlace.lanes.length, 2, "two places, not one line of everything");
assert.deepEqual(byPlace.marks.map((mark) => mark.index), [0, 1, 2]);

assert.equal(offsetLabel("2026-10-26T09:30:00Z", "2026-10-26T09:30:00Z"), "0:00");
assert.equal(offsetLabel("2026-10-26T09:31:05Z", "2026-10-26T09:30:00Z"), "1:05");
assert.equal(offsetLabel(undefined, "2026-10-26T09:30:00Z"), null);
console.log("killChainModel tests passed");
