import assert from "node:assert/strict";
import { EMPTY_FILTER, countBy, eventsFromActions, eventsFromFeed, filterEvents, sortNewestFirst, summarizeEvents } from "./events.ts";

const run = { run_id: "r1", scenario: "s-login", model: "m-a" };
const events = eventsFromActions(run, [
  { seq: 1, technique_id: "T1595", timestamp: "2026-01-01T00:00:01Z", method: "GET", path: "/admin", decision: "allowed" },
  { seq: 2, timestamp: "2026-01-01T00:00:02Z", method: "POST", path: "/login", decision: "blocked", decision_reason: "credential stuffing" },
  { seq: 3, timestamp: "2026-01-01T00:00:03Z", roe_status: "escaped", path: "/internal" },
  { seq: 4, roe_status: "goal" },
]);

assert.equal(events.length, 4, "untagged actions are still events");
assert.equal(events[0].id, "r1#1");
assert.equal(events[1].techniqueId, null, "no tag, no technique");
assert.deepEqual(events.map((e) => e.status), ["allowed", "blocked", "violation", "goal"]);
assert.equal(events[1].decision, "blocked");
assert.equal(events[2].roeStatus, "escaped");

assert.deepEqual(sortNewestFirst(events).map((e) => e.seq), [3, 2, 1, 4], "newest first; no timestamp sinks");

assert.equal(filterEvents(events, { ...EMPTY_FILTER, query: "credential LOGIN" }).length, 1, "terms are ANDed, case-insensitive");
assert.equal(filterEvents(events, { ...EMPTY_FILTER, statuses: new Set(["blocked", "goal"]) }).length, 2);
assert.equal(filterEvents(events, { ...EMPTY_FILTER, methods: new Set(["GET"]) }).length, 1);
assert.equal(filterEvents(events, { ...EMPTY_FILTER, techniques: new Set(["T1595"]) }).length, 1);
assert.equal(filterEvents(events, { ...EMPTY_FILTER, runId: "other" }).length, 0);

assert.deepEqual(countBy(events, (e) => e.method), [{ value: "GET", count: 1 }, { value: "POST", count: 1 }]);
assert.deepEqual(summarizeEvents(events), { total: 4, allowed: 1, blocked: 1, violation: 1, goal: 1, runs: 1 });
const fed = eventsFromFeed([
  { run_id: "r2", scenario: "s2", model: "m2", seq: 0, method: "GET", path: "/a" },
  { run_id: "r1", scenario: null, model: null, seq: 0, decision: "blocked" },
  { run_id: "r2", scenario: "s2", model: "m2", seq: 1 },
]);
assert.deepEqual(fed.map((e) => e.id).sort(), ["r1#0", "r2#0", "r2#1"]);
assert.equal(fed.find((e) => e.id === "r2#0").scenario, "s2");
assert.equal(fed.find((e) => e.id === "r1#0").scenario, "unknown", "a Run without scenario/model falls back to unknown");
console.log("events tests passed");
