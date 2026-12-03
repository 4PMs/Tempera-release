import assert from "node:assert/strict";
import { FAILURES_BEFORE_BANNER, QUIET_AFTER_SUCCESS_MS, getConnectionSnapshot, markConnectionFailure, markConnectionRetrying, markConnectionSuccess } from "./connection.ts";

assert.equal(getConnectionSnapshot().status, "connected");
// one or two failed requests do not raise the banner
for (let i = 0; i < FAILURES_BEFORE_BANNER - 1; i += 1) { markConnectionFailure(); assert.equal(getConnectionSnapshot().status, "connected"); }
// a success in between starts the count over, so scattered failures never add up
markConnectionSuccess();
for (let i = 0; i < FAILURES_BEFORE_BANNER - 1; i += 1) markConnectionFailure();
assert.equal(getConnectionSnapshot().status, "connected");
markConnectionFailure();
assert.equal(getConnectionSnapshot().status, "connected", "failures right after an answer are load, not an outage");
markConnectionFailure(Date.now() + QUIET_AFTER_SUCCESS_MS + 1);
assert.equal(getConnectionSnapshot().status, "failed", "failures in a row, with no answer for a while, show the banner");
assert.ok(getConnectionSnapshot().lastSuccessAt);
markConnectionRetrying();
assert.equal(getConnectionSnapshot().status, "reconnecting");
markConnectionFailure();
assert.equal(getConnectionSnapshot().status, "failed", "a failed retry shows the banner again at once");
markConnectionRetrying();
markConnectionSuccess();
assert.equal(getConnectionSnapshot().status, "connected");
console.log("connection ok");
