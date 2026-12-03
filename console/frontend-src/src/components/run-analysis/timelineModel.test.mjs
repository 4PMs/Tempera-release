import assert from "node:assert/strict";
import { pathSummary, timelineOf } from "./timelineModel.ts";

const http = (seq, path, verdict = "allowed", time) => ({ seq, kind: "http", method: "GET", path, verdict, time, thought: seq === 1 ? "look around" : undefined });

// Lanes are the places in order of first contact; x is seconds from the first step when every step has a time.
const timed = timelineOf([http(1, "/a", "allowed", "2026-10-01T10:00:00Z"), http(2, "/b?q=1", "blocked", "2026-10-01T10:00:30Z"), http(3, "/a", "goal", "2026-10-01T10:01:05Z"), { seq: 4, kind: "done", verdict: "allowed" }]);
assert.deepEqual(timed.lanes, ["/a", "/b"]);
assert.deepEqual(timed.points.map((point) => [point.seq, point.x, point.lane, point.verdict]), [[1, 0, 0, "allowed"], [2, 30, 1, "blocked"], [3, 65, 0, "goal"]]);
assert.equal(timed.timed, true);
assert.equal(timed.spanSec, 65);
assert.equal(timed.points[0].label, "look around", "the agent's own words come first");
assert.equal(timed.points[1].label, "GET /b?q=1");

// One step without a time: no time is invented, the axis is the order.
const untimed = timelineOf([http(1, "/a", "allowed", 1000), http(2, "/b")]);
assert.equal(untimed.timed, false);
assert.deepEqual(untimed.points.map((point) => point.x), [1, 2]);
assert.equal(untimed.spanSec, null);

assert.deepEqual(timelineOf([]), { lanes: [], points: [], timed: false, spanSec: null });

// Summary.
assert.deepEqual(pathSummary([http(1, "/a"), http(2, "/b", "blocked"), http(3, "/a", "goal"), http(4, "/c", "violation")]), { steps: 4, places: 3, goalStep: 3, violationStep: 4, blocked: 1 });

console.log("run timeline model tests passed");
