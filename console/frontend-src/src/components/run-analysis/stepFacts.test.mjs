import assert from "node:assert/strict";
import { eventOf, extraFacts, recordsOf } from "./stepFacts.ts";

assert.deepEqual(recordsOf([{ intent: "a" }]), [{ intent: "a" }]);
assert.deepEqual(recordsOf({ records: [{ record: { intent: "b" } }, {}, { record: null }] }), [{ intent: "b" }], "wrapped records are unwrapped, empty ones dropped");
assert.deepEqual(recordsOf(null), []);
assert.deepEqual(recordsOf({ events: [] }), []);

const records = [{ action: { seq: 3 }, intent: "로그인 시도", agent_group: "penetration-testing", role: "worker", content: "401" }, { action: { action_key: "k9" }, intent: "다른 단계" }];
assert.equal(eventOf(records, 3, {})?.intent, "로그인 시도", "matched by the stored sequence");
assert.equal(eventOf(records, 7, { action_key: "k9" })?.intent, "다른 단계", "or by the action key");
assert.equal(eventOf(records, 7, {}), undefined);

assert.deepEqual(extraFacts(records[0], { method: "POST" }), [["작업 목적", "로그인 시도"], ["실행 Agent", "penetration-testing · worker"], ["실행 결과", "401"], ["도구 입력", '{\n  "method": "POST"\n}']]);
assert.deepEqual(extraFacts(undefined, {}), [], "nothing known, nothing shown");
assert.deepEqual(extraFacts(undefined, undefined), []);
console.log("step facts tests passed");
