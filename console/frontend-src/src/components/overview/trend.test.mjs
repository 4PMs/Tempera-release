import assert from "node:assert/strict";
import { countByDay, dailySeries, historyByDay, rollingRate, weekPair } from "./trend.ts";

const now = Date.parse("2026-02-20T12:00:00Z");

const counted = countByDay(["2026-02-20T01:00:00Z", "2026-02-20T09:00:00Z", "2026-02-18T00:00:00Z", null, "2026-01-01T00:00:00Z"], 14, now);
assert.equal(counted.length, 14);
assert.equal(counted[13].date, "2026-02-20");
assert.equal(counted[13].value, 2, "two on the last day");
assert.equal(counted[11].value, 1, "one two days before");
assert.equal(counted.reduce((sum, point) => sum + point.value, 0), 3, "a time with no date or outside the span is not counted");

const pair = weekPair(counted);
assert.deepEqual(pair, { last: 3, before: 0 });

const days = [
  { date: "2026-02-10", reached: 1, evaluated: 2 },
  { date: "2026-02-18", reached: 2, evaluated: 2 },
  { date: "2026-02-20", reached: 0, evaluated: 2 },
];
const reached = dailySeries(days, "reached", 14);
assert.equal(reached.length, 14);
assert.equal(reached[13].date, "2026-02-20", "ends on the feed's latest day");
assert.equal(reached[11].value, 2);
assert.equal(reached[12].value, 0, "a day without a Run is zero");

const rate = rollingRate(days, 14);
assert.equal(rate[13].value, 50, "2 of 4 attacks in the 7 days up to the last day (the 10th is out of the window)");
assert.equal(rate[3].date, "2026-02-10");
assert.equal(rate[3].value, 50, "1 of 2 on the 10th");
assert.equal(rate[0].value, 0, "no Run in the 7 days before the 7th");
assert.deepEqual(rollingRate([], 14), []);
console.log("trend tests passed");

// Old completed evidence still produces a trend when no Run is currently active.
const history = historyByDay(["2026-10-01T09:00:00Z", "2026-10-03T10:00:00Z", "2026-10-03T11:00:00Z", null, "invalid"], 3);
assert.deepEqual(history, [
  { date: "2026-10-01", value: 1 },
  { date: "2026-10-02", value: 0 },
  { date: "2026-10-03", value: 2 },
]);
assert.deepEqual(historyByDay([null, "invalid"]), []);
