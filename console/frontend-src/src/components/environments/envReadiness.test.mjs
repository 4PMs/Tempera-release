import assert from "node:assert/strict";
import { readinessReasons, readinessWords } from "./envModel.ts";

const checks = [{ id: "approval", status: "fail" }, { id: "ports", status: "warn" }, { id: "reachable", status: "fail" }, { id: "contact", status: "pass" }, { id: "window", status: "skip" }];
assert.deepEqual(readinessReasons({ blocking: ["reachable"], checks }), ["reachable", "approval", "ports"], "what refuses a Run first, then other failures, then warnings, each once");
assert.deepEqual(readinessReasons({ blocking: [], checks: [{ id: "scope", status: "pass" }] }), []);
assert.deepEqual(readinessReasons({ blocking: ["approval"] }), ["approval"], "a summary without per-check rows still names what blocks");

assert.deepEqual(readinessWords("ready", []), { text: "준비됨", title: "" });
assert.deepEqual(readinessWords("blocked", ["approval"]), { text: "시작 불가 · 승인", title: "승인" });
assert.deepEqual(readinessWords("attention", ["ports", "contact"]), { text: "확인 필요 · 허용 포트 외 1", title: "허용 포트 · 비상 연락처" });
assert.deepEqual(readinessWords("attention", []), { text: "확인 필요", title: "" }, "no reason known, no reason invented");
console.log("env readiness tests passed");
