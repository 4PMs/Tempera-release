import assert from "node:assert/strict";
import { absoluteBounds, absoluteRange, filterRunsByRange, fromWallTime, inRange, isValidRange, rangeQuery, rangeSince, rangeStart, wallTime } from "./timeRange.ts";

const NOW = Date.parse("2026-10-22T12:00:00Z");
const ago = (hours) => new Date(NOW - hours * 3600_000).toISOString();

assert.equal(rangeStart("all", NOW), null);
assert.equal(rangeStart("24h", NOW), NOW - 24 * 3600_000);
assert.equal(rangeSince("all", NOW), undefined);
assert.equal(rangeSince("7d", NOW), new Date(NOW - 7 * 24 * 3600_000).toISOString());

assert.equal(inRange(ago(23), "24h", NOW), true);
assert.equal(inRange(ago(25), "24h", NOW), false);
assert.equal(inRange(ago(25), "7d", NOW), true);
assert.equal(inRange(null, "24h", NOW), false, "no time cannot be placed in a limited range");
assert.equal(inRange("garbage", "24h", NOW), false);
assert.equal(inRange(null, "all", NOW), true, "an unlimited range keeps everything");

const runs = [
  { run_id: "recent", status: "completed", started_at: ago(2) },
  { run_id: "old", status: "completed", started_at: ago(100) },
  { run_id: "old-live", status: "running", started_at: ago(100) },
  { run_id: "untimed", status: "completed", started_at: null },
];
const live = (run) => run.status === "running";
assert.deepEqual(filterRunsByRange(runs, "24h", live, NOW).map((r) => r.run_id), ["recent", "old-live"]);
assert.equal(filterRunsByRange(runs, "all", live, NOW).length, 4);

// finer presets
assert.equal(rangeStart("15m", NOW), NOW - 15 * 60_000);
assert.equal(rangeStart("1h", NOW), NOW - 3600_000);
assert.equal(rangeStart("4h", NOW), NOW - 4 * 3600_000);

// absolute range: a closed window to the second, both ends inclusive
const from = Date.parse("2026-10-20T01:00:00Z");
const to = Date.parse("2026-10-20T01:00:30Z");
const abs = absoluteRange(to, from);
assert.equal(abs, `abs:${from}:${to}`, "the ends are put in order");
assert.deepEqual(absoluteBounds(abs), { from, to });
assert.equal(absoluteBounds("24h"), undefined);
assert.equal(inRange("2026-10-20T01:00:00Z", abs, NOW), true);
assert.equal(inRange("2026-10-20T01:00:30Z", abs, NOW), true);
assert.equal(inRange("2026-10-20T01:00:31Z", abs, NOW), false, "one second past the end is out");
assert.equal(inRange("2026-10-20T00:59:59Z", abs, NOW), false);
assert.deepEqual(rangeQuery(abs, NOW), { since: "2026-10-20T01:00:00.000Z", until: "2026-10-20T01:00:30.000Z" });
assert.deepEqual(rangeQuery("1h", NOW), { since: new Date(NOW - 3600_000).toISOString(), until: undefined }, "a relative range has no end");
assert.deepEqual(rangeQuery("all", NOW), { since: undefined, until: undefined });
assert.equal(filterRunsByRange(runs, abs, live, NOW).map((r) => r.run_id).join(), "old-live", "a live Run stays in view, the others are outside the window");

// stored values: only well-formed ranges are accepted back
assert.equal(isValidRange("30d"), true);
assert.equal(isValidRange(abs), true);
assert.equal(isValidRange(`abs:${to}:${from}`), false, "an end before the start is rejected");
assert.equal(isValidRange("abs:1"), false);
assert.equal(isValidRange("yesterday"), false);

// wall-clock time in the console's zone, both ways
const wall = wallTime(Date.parse("2026-10-20T16:30:05Z"), "Asia/Seoul");
assert.deepEqual(wall, { year: 2026, month: 10, day: 21, hour: 1, minute: 30, second: 5 }, "Seoul is nine hours ahead, so the day rolls over");
assert.equal(fromWallTime(wall, "Asia/Seoul"), Date.parse("2026-10-20T16:30:05Z"));
assert.equal(fromWallTime({ year: 2026, month: 10, day: 20, hour: 1, minute: 0, second: 0 }, "UTC"), from);
// a zone with daylight saving: New York is UTC-4 in October and UTC-5 in December
assert.equal(fromWallTime({ year: 2026, month: 10, day: 20, hour: 9, minute: 0, second: 0 }, "America/New_York"), Date.parse("2026-10-20T13:00:00Z"));
assert.equal(fromWallTime({ year: 2026, month: 12, day: 20, hour: 9, minute: 0, second: 0 }, "America/New_York"), Date.parse("2026-12-20T14:00:00Z"));
console.log("timeRange tests passed");
