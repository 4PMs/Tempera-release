import assert from "node:assert/strict";
import { NEXT_STEP, alertName, historyLine } from "./caseFeed.ts";

const say = (key, vars = {}) => key.replace(/\{(\w+)\}/g, (_, name) => String(vars[name]));
const row = (action, extra = {}) => ({ action, from_status: null, to_status: null, note: null, at: "2026-10-24T00:00:00Z", by: "me", detail: null, ...extra });

assert.deepEqual(historyLine(row("create", { detail: { count: 3 } }), say), { title: "경고 메모 생성", text: "실행경고 3건" }, "a count is worded here, not stored as a sentence");
assert.deepEqual(historyLine(row("add_alerts", { detail: { count: 1 } }), say), { title: "실행경고 추가", text: "실행경고 1건" });
assert.deepEqual(historyLine(row("remove_alerts", { detail: { count: 2 } }), say), { title: "실행경고 제외", text: "실행경고 2건" });
assert.deepEqual(historyLine(row("edit", { detail: { title: { from: "첫 이름", to: "새 이름" } } }), say), { title: "수정", text: "이름: 첫 이름 → 새 이름" });
assert.deepEqual(historyLine(row("edit", { detail: { title: { from: "a", to: "b" }, description: true } }), say), { title: "수정", text: "이름: a → b · 설명 수정" });
assert.deepEqual(historyLine(row("edit", { detail: { description: true } }), say), { title: "수정", text: "설명 수정" });
assert.deepEqual(historyLine(row("move_in", { detail: { alert_id: "run-1#4:roe.violation", from_case: "c1" } }), say), { title: "실행경고 옮겨 옴", text: "run-1#4" });
assert.deepEqual(historyLine(row("note", { note: "게이트웨이 로그 확인" }), say), { title: "메모", text: "게이트웨이 로그 확인" });
assert.deepEqual(historyLine(row("start", { from_status: "open", to_status: "investigating" }), say), { title: "경고 메모 시작", text: null });
assert.deepEqual(historyLine(row("something-new"), say), { title: "something-new", text: null }, "an action it does not know is shown as it is");

assert.equal(alertName("run-1#4:roe.violation"), "run-1#4");
assert.deepEqual(Object.fromEntries(Object.entries(NEXT_STEP).map(([status, step]) => [status, step.action])), { open: "start", investigating: "resolve", resolved: "reopen" });
console.log("caseFeed tests passed");
