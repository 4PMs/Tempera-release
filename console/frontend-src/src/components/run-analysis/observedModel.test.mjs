import assert from "node:assert/strict";
import { bucketsOf, curlOf, filterObserved, observed, statusClassOf } from "./observedModel.ts";

const row = (seq, time, verdict, extra = {}) => ({ seq, kind: "http", time: `2026-10-26T09:00:${String(time).padStart(2, "0")}Z`, verdict, method: "GET", path: `/p${seq}`, status: 200, ...extra });
const rows = [row(0, 0, "allowed"), row(1, 10, "blocked", { status: 403 }), row(2, 20, "violation"), row(3, 30, "goal", { path: "/rest/basket/2" }), { seq: 4, kind: "done", verdict: "allowed" }];

assert.equal(observed(rows).length, 4, "the step that ends the Run records nothing");
assert.deepEqual(["2xx", "3xx", "4xx", "5xx", "none"], [statusClassOf(204), statusClassOf(301), statusClassOf(404), statusClassOf(502), statusClassOf(undefined)]);

// Two slices of the 30 seconds: 0 and 10 in the first, 20 and the last (30) in the second.
const buckets = bucketsOf(observed(rows), 2);
assert.equal(buckets.length, 2);
assert.deepEqual(buckets.map((b) => b.total), [2, 2]);
assert.deepEqual([buckets[0].counts.blocked, buckets[1].counts.goal], [1, 1]);
assert.equal(bucketsOf([row(0, 5, "allowed"), row(1, 5, "allowed")], 10).length, 1, "records at one moment are one bucket");
assert.deepEqual(bucketsOf([], 5), []);

const none = { verdicts: new Set(), classes: new Set(), query: "", range: null };
assert.equal(filterObserved(observed(rows), none).length, 4);
assert.deepEqual(filterObserved(observed(rows), { ...none, verdicts: new Set(["blocked", "goal"]) }).map((r) => r.seq), [1, 3]);
assert.deepEqual(filterObserved(observed(rows), { ...none, classes: new Set(["4xx"]) }).map((r) => r.seq), [1]);
assert.deepEqual(filterObserved(observed(rows), { ...none, query: "basket" }).map((r) => r.seq), [3]);
assert.deepEqual(filterObserved(observed(rows), { ...none, range: { from: buckets[1].from, to: buckets[1].to } }).map((r) => r.seq), [2, 3], "the last window holds the last record");
assert.deepEqual(filterObserved(observed(rows), { ...none, range: { from: buckets[0].from, to: buckets[0].to } }).map((r) => r.seq), [0, 1], "a window ends where the next begins");

assert.equal(curlOf(row(0, 0, "allowed", { method: "post", path: "/rest/user/login" }), "http://t:3000/"), "curl -X POST 'http://t:3000/rest/user/login'");
assert.equal(curlOf({ seq: 1, kind: "browser" }), null);
console.log("observed model tests passed");
