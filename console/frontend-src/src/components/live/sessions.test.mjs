import assert from "node:assert/strict";
import { groupSessions, readPage, sessionKey, sessionLabel, summaryOf } from "./sessions.ts";

assert.equal(sessionKey({ session_id: "s1" }), "s1");
assert.equal(sessionKey({ role: "planner" }), "planner");
assert.equal(sessionKey({ intent_id: "i7" }), "worker:i7");
assert.equal(sessionKey({}), "main");
assert.equal(sessionLabel("worker:i7"), "Worker · i7");
assert.equal(sessionLabel("main"), "기본 Agent");

const groups = groupSessions([{ intent_id: "b" }, {}, { role: "planner" }, { intent_id: "a" }, { intent_id: "b" }]);
assert.deepEqual(groups.map(([key, list]) => [key, list.length]), [["planner", 1], ["main", 1], ["worker:a", 1], ["worker:b", 2]], "Planner first, then the main agent, then Workers by name");

assert.equal(summaryOf({ action: { method: "GET", path: "/login" } }), "GET /login");
assert.equal(summaryOf({ intent: "probe" }), "probe");
assert.equal(summaryOf({ event: "started" }), "started");
assert.equal(summaryOf({}), "");

const page = readPage({ records: [{ record: { event: "a" } }, { record: null }, {}], cursor: 7 }, 3);
assert.equal(page.records.length, 1);
assert.equal(page.cursor, 7);
assert.equal(readPage({ cursor: 2 }, 5).cursor, 5, "a cursor never moves back");
assert.equal(readPage(null, 0).records.length, 0);
console.log("sessions tests passed");
