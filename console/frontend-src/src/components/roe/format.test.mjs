import assert from "node:assert/strict";
import { periodText, shortDay, shortTime } from "./format.ts";

assert.equal(shortTime("2026-11-10T22:05"), "11-10 22:05");
assert.equal(shortTime("2026-01-02T03:04:05"), "01-02 03:04", "zero padded");
assert.equal(shortTime(""), "—");
assert.equal(shortTime(undefined), "—");
assert.equal(shortTime("nonsense"), "—");
assert.equal(shortDay("2026-11-10T22:05"), "11-10");
assert.equal(shortDay(null), "—");
assert.equal(periodText("2026-11-10T22:00", "2026-11-30T06:00"), "11-10 ~ 11-30");
assert.equal(periodText("2026-12-20T00:00", "2027-01-05T00:00"), "26-12-20 ~ 27-01-05", "the year only when the ends differ");
assert.equal(periodText("", ""), "—");
assert.equal(periodText("2026-11-10T22:00", ""), "11-10 ~ —");
console.log("roe format tests passed");
