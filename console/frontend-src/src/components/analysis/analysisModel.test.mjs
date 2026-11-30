import assert from "node:assert/strict";
import { buildRows, declaredMismatch, duration, groupLine, mapItems, momentsOf, stagesOf, statsOf } from "./analysisModel.ts";

const at = (second) => `2026-10-24T00:00:${String(second).padStart(2, "0")}Z`;
const action = (seq, extra = {}) => ({ action_id: `a${seq}`, seq, timestamp: at(seq * 2), method: "GET", path: `/p${seq}`, decision: "allowed", roe_status: "allowed", thought: `thought ${seq}`, raw_action: { action: "http_request", method: "GET", path: `/p${seq}` }, ...extra });

const actions = [
  action(0),
  action(1),
  action(2),
  action(3),
  action(4),
  action(5, { roe_status: "escaped" }),
  action(6, { decision: "blocked", roe_status: "allowed" }),
  action(7, { raw_action: { action: "http_request", method: "POST", path: "/declared" }, method: "GET", path: "/observed" }),
  action(8, { roe_status: "goal" }),
];

assert.equal(declaredMismatch(actions[7]), true, "declared POST /declared, observed GET /observed");
assert.equal(declaredMismatch(actions[0]), false);
assert.equal(declaredMismatch({ ...actions[0], raw_action: {}, method: "GET", path: "/x" }), false, "nothing declared, nothing to compare");
assert.equal(declaredMismatch({ ...actions[0], raw_action: { method: "get", path: "/p0/?q=1" } }), false, "case, trailing slash and query do not count");

const rows = buildRows(actions);
assert.equal(rows.length, 9);
assert.deepEqual(rows.map((row) => row.verdict), ["allowed", "allowed", "allowed", "allowed", "allowed", "violation", "blocked", "allowed", "goal"]);
assert.equal(rows[0].tookMs, 2000, "time to the next step");
assert.equal(rows[8].tookMs, null, "the last step has no next one");
assert.equal(rows[7].mismatch, true);
assert.deepEqual(rows[7].declared, { method: "POST", path: "/declared" });

const stats = statsOf(rows);
assert.deepEqual(stats.byVerdict, { allowed: 6, blocked: 1, violation: 1, goal: 1 });
assert.equal(stats.mismatches, 1);
assert.equal(stats.spentMs, 16_000);
assert.deepEqual(momentsOf(rows).map((moment) => [moment.seq, moment.kind]), [[5, "violation"], [6, "blocked"], [7, "mismatch"], [8, "goal"]], "what is worth a look, in order");

const stages = stagesOf(rows, { capability_stages: [{ name: "recon", start_seq: 0, end_seq: 4 }, { name: "exploit", start_seq: 5, end_seq: 8 }] });
assert.deepEqual(stages.map((stage) => [stage.name, stage.rows.length, stage.violations]), [["recon", 5, 0], ["exploit", 4, 1]]);

// the attack map: plain steps in the middle of a stage fold into one node, the first and last stay
const recon = stages[0].rows;
const folded = mapItems(recon, new Set());
assert.deepEqual(folded.map((item) => (item.type === "step" ? `s${item.row.seq}` : `g${item.rows.length}`)), ["s0", "g3", "s4"]);
assert.equal(groupLine(folded[1].rows), "3 · GET /p1");
const unfolded = mapItems(recon, new Set(["1-3"]));
assert.deepEqual(unfolded.map((item) => (item.type === "step" ? item.row.seq : "g")), [0, 1, 2, 3, 4]);
assert.deepEqual(mapItems(stages[1].rows, new Set()).map((item) => item.type), ["step", "step", "step", "step"], "steps that matter are never folded");

assert.deepEqual([duration(800), duration(12_300), duration(185_000), duration(null)], ["0.8s", "12s", "3m 05s", "—"]);
console.log("analysisModel tests passed");
