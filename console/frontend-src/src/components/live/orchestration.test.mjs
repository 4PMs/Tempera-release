import assert from "node:assert/strict";
import { coverageOf, decisionChips, endedOnReservation, instructionWhy, outcomeOf, reasonLabel, tokensOf, troubled, working, workerRows } from "./orchestration.ts";

assert.equal(reasonLabel("stalled"), "진행 정체");
assert.equal(reasonLabel("policy_limited"), "응답을 증거로 남기지 못해 종료(안전 필터 실패)", "not a step/run limit: shown in words, not as the raw key");
assert.deepEqual(outcomeOf({ reason: "policy_limited" }, "failed"), ["안전 필터 실패", "bad"]);
assert.equal(reasonLabel("something_new"), "something new", "a reason the table does not know keeps its own text");
assert.equal(reasonLabel(null), "—");

assert.deepEqual(outcomeOf({ reason: "goal_completed" }, "completed"), ["목표 달성", "ok"]);
assert.deepEqual(outcomeOf({ reason: "operator_paused" }, "stopped"), ["운영자 중단", "none"], "the Run's state decides when the operator ended a paused Run");
assert.deepEqual(outcomeOf(null, "paused"), ["일시정지 중", "none"]);
assert.deepEqual(outcomeOf(null, null), ["실행 중", "none"]);

const view = { objectives: [{ coverage: [{ state: "covered" }, { state: "open" }] }, { coverage: [{ state: "covered" }] }], model_usage: { by_agent: { a: { total_tokens: 10 }, b: { total_tokens: 5 } }, total_tokens: 99 } };
assert.deepEqual(coverageOf(view), [2, 3]);
assert.equal(tokensOf(view), 15, "the agents' own sum wins over the total");
assert.equal(tokensOf({ model_usage: { total_tokens: 99 } }), 99);
assert.equal(tokensOf({}), null, "nothing measured is not zero");

assert.equal(endedOnReservation({ exhausted: true, used: 90, configured: 100 }), true);
assert.equal(endedOnReservation({ exhausted: true, used: 100, configured: 100 }), false);
assert.equal(endedOnReservation(undefined), false);

const crew = { workers: [{ worker: "w1", current_intent: "i1" }, { worker: "w2", current_intent: null }, { worker: "w3", current_intent: "i2" }, { worker: "w4", current_intent: "i3" }, { worker: "w5", current_intent: "i4" }], intents: [{ intent_id: "i1", methodology_id: "m", completion_conditions: ["g"] }] };
const now = working(crew);
assert.equal(now.items.length, 3);
assert.equal(now.more, 1);
assert.deepEqual(now.items[0], { worker: "w1", intent: "i1", methodology: "m", goal: "g" });

const say = (text) => text;
assert.equal(instructionWhy("outside_scope: 10.0.0.1", say), "범위 밖 (10.0.0.1)");
assert.equal(instructionWhy("too_long", say), "지시가 너무 김");
assert.equal(instructionWhy("odd", say), "odd");
assert.equal(troubled([{ id: 1, state: "applied" }, { id: 2, state: "rejected" }, { id: 3, state: "applied", reason: "partly_refused" }]).length, 2);

assert.deepEqual(decisionChips({ awaiting_approval: 2, impact_blocked: 0, duplicate_removed: 1 }, 1).map((c) => [c.kind, c.n]), [["awaiting_approval", 2], ["duplicate_removed", 1], ["safe_proof", 1]], "a kind with none is left out, and the first is what the Run waits for");

const roster = {
  workers: [
    { worker: "worker-1", current_intent: "i1", intents: ["i0", "i1"] },
    { worker: "worker-2", current_intent: null, intents: ["i2"] },
    { worker: "worker-3", current_intent: null, intents: [] },
  ],
  intents: [
    { intent_id: "i0", state: "done" },
    { intent_id: "i1", state: "running", methodology_id: "m", completion_conditions: ["read the admin panel"] },
    { intent_id: "i2", state: "done" },
  ],
};
const rows = workerRows(roster);
assert.deepEqual(rows[0], { worker: "worker-1", status: "working", currentGoal: "read the admin panel", done: 1, total: 2 }, "one intent done, one running under the current one: working, 1/2");
assert.deepEqual(rows[1], { worker: "worker-2", status: "done", currentGoal: undefined, done: 1, total: 1 }, "no current intent, every assigned one done: done");
assert.deepEqual(rows[2], { worker: "worker-3", status: "idle", currentGoal: undefined, done: 0, total: 0 }, "nothing assigned yet and nothing running: idle");
console.log("orchestration tests passed");
