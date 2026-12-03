import assert from "node:assert/strict";
import { durationChange, rateChange, violationChange, windows } from "./kpiTrend.ts";

const day = (date, extra = {}) => ({ date, reached: 0, evaluated: 1, ...extra });

// Windows hang on the latest day with Runs: its 7 days, and the 7 before.
const days = [day("2026-10-01"), day("2026-10-10"), day("2026-10-14")];
const { recent, before } = windows(days);
assert.deepEqual(recent.map((item) => item.date), ["2026-10-10", "2026-10-14"]);
assert.deepEqual(before.map((item) => item.date), ["2026-10-01"], "13 days back is in the week before; older is in neither");
assert.deepEqual(windows([]), { recent: [], before: [] });

// Rate: points moved; null when a week has nothing evaluated.
assert.equal(rateChange([day("2026-10-01", { reached: 1, evaluated: 4 }), day("2026-10-14", { reached: 3, evaluated: 4 })]), 50);
assert.equal(rateChange([day("2026-10-14", { reached: 3, evaluated: 4 })]), null);

// Duration: seconds, negative is faster; only recorded times count.
assert.equal(durationChange([day("2026-10-01", { durations_sec: [60, 100] }), day("2026-10-14", { durations_sec: [40] })]), -40);
assert.equal(durationChange([day("2026-10-01"), day("2026-10-14", { durations_sec: [40] })]), null);

// Violations: more or fewer than the week before.
assert.equal(violationChange([day("2026-10-01", { violations: 1 }), day("2026-10-14", { violations: 4 })]), 3);
assert.equal(violationChange([day("2026-10-14", { violations: 4 })]), null);

console.log("kpi trend tests passed");
