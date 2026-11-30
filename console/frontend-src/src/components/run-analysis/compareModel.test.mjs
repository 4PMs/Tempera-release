import assert from "node:assert/strict";
import { compareRuns, previousRun } from "./compareModel.ts";

const digest = (extra = {}) => ({ reached: true, steps: 8, durationSec: 100, score: 7.5, proven: ["CWE-89", "CWE-79"], ...extra });

// Changes are after minus before; a figure missing on either side has no change.
const result = compareRuns(digest({ steps: 5, durationSec: 60.5, score: 9.8, proven: ["CWE-89", "CWE-94"] }), digest());
assert.deepEqual(result.rows.map((row) => [row.key, row.change]), [["reached", null], ["steps", -3], ["durationSec", -39.5], ["score", 2.3], ["proven", 0]]);
assert.deepEqual([result.gained, result.lost], [["CWE-94"], ["CWE-79"]], "gained: proven now and not before; lost: proven before and not now");
assert.equal(compareRuns(digest({ score: null }), digest()).rows.find((row) => row.key === "score").change, null);
assert.deepEqual(compareRuns(digest(), digest()).gained, []);

// The previous Run is the latest finished one of the same scenario that started earlier.
const run = (id, extra = {}) => ({ run_id: id, scenario: "s", started_at: `2026-10-0${id}T00:00:00Z`, status: "completed", ...extra });
const runs = [run("1"), run("2"), run("3"), run("4", { scenario: "other" }), run("5", { status: "running" })];
assert.equal(previousRun(runs, run("3"))?.run_id, "2");
assert.equal(previousRun(runs, run("1")), undefined, "the first Run has no earlier one");
assert.equal(previousRun(runs, run("4", { scenario: "other" })), undefined);
assert.equal(previousRun(runs, { run_id: "x", scenario: "s", started_at: null }), undefined);
assert.equal(previousRun(runs, run("9"))?.run_id, "3", "a Run still going is not a comparison");

console.log("run compare model tests passed");
