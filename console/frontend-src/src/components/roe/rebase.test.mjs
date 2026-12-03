import assert from "node:assert/strict";
import { daysOf, rebase, shiftLocal } from "./rebase.ts";

assert.equal(shiftLocal("2026-11-10T22:00", 3), "2026-11-13T22:00");
assert.equal(shiftLocal("2026-11-30T22:00", 1), "2026-12-01T22:00", "across a month");
assert.equal(shiftLocal("", 5), "", "an empty time stays empty (a test with no time of its own)");
assert.equal(shiftLocal("not a time", 5), "not a time");

const form = {
  valid_from: "2026-11-10T22:00", valid_until: "2026-11-15T06:00",
  exceptions: [{ from: "2026-11-12T00:00", until: "2026-11-14T00:00" }],
  test_cases: [{ at: "" }, { at: "2026-11-13T00:00" }],
};
const moved = rebase(form, new Date("2027-03-01T15:30:00"));
assert.equal(moved.valid_from, "2027-03-01T22:00", "the period starts today, at the same hour");
assert.equal(daysOf(moved.valid_from, moved.valid_until), daysOf(form.valid_from, form.valid_until), "and keeps its length");
assert.equal(moved.exceptions[0].from, "2027-03-03T00:00", "an exception keeps its place inside the period");
assert.equal(moved.test_cases[0].at, "");
assert.equal(moved.test_cases[1].at, "2027-03-04T00:00", "so does the time of a test");
assert.deepEqual(rebase({ ...form, valid_from: "" }, new Date("2027-03-01")).valid_from, "", "no start, nothing to move");
assert.equal(daysOf("2026-11-10T22:00", "2026-11-15T06:00"), 5);
assert.equal(daysOf("", ""), 0);
console.log("roe rebase tests passed");
