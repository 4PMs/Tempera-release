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

// A legacy Run with no scenario recorded, or one renamed since, still gets a comparison: the latest finished Run of the same
// environment stands in, so a Run history isn't silently empty just because its scenario field doesn't match.
const envRuns = [
  { run_id: "e1", scenario: undefined, environment: "staging", started_at: "2026-10-01T00:00:00Z", status: "completed" },
  { run_id: "e2", scenario: "renamed-scenario", environment: "staging", started_at: "2026-10-02T00:00:00Z", status: "completed" },
  { run_id: "e3", scenario: "other-env-scenario", environment: "prod", started_at: "2026-10-01T12:00:00Z", status: "completed" },
];
assert.equal(previousRun(envRuns, { run_id: "e2", scenario: "renamed-scenario", environment: "staging", started_at: "2026-10-02T00:00:00Z" })?.run_id, "e1", "no earlier Run shares the (renamed) scenario, so the latest earlier Run of the same environment is used instead");
assert.equal(previousRun(envRuns, { run_id: "x", scenario: "unseen-scenario", environment: "prod", started_at: "2026-10-03T00:00:00Z" })?.run_id, "e3", "an environment match is only a fallback, and still only matches Runs in that same environment");
assert.equal(previousRun(envRuns, { run_id: "x", scenario: "unseen-scenario", started_at: "2026-10-03T00:00:00Z" }), undefined, "with neither scenario nor environment to match, there is nothing to compare against");

// A quick/ad-hoc Run records neither a scenario nor an environment. Its history must still compare against the latest
// finished Run that started before it, rather than showing the empty placeholder for every Run.
const quickRuns = [
  { run_id: "q1", scenario: "", environment: "", started_at: "2026-10-01T00:00:00Z", status: "completed" },
  { run_id: "q2", scenario: "", environment: "", started_at: "2026-10-02T00:00:00Z", status: "completed" },
];
assert.equal(previousRun(quickRuns, { run_id: "x", scenario: "", environment: "", started_at: "2026-10-02T00:00:00Z" })?.run_id, "q1", "a quick Run with no scenario or environment compares against the latest earlier finished Run");
assert.equal(previousRun(quickRuns, { run_id: "x", scenario: "", environment: "", started_at: "2026-10-01T00:00:00Z" }), undefined, "the first quick Run still has no earlier one");

console.log("run compare model tests passed");
