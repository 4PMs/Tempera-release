import assert from "node:assert/strict";
import { findProblems } from "./problems.ts";

const good = {
  company_id: "c", engagement_id: "e", label: "나루 점검", environment_id: "env", valid_from: "2026-11-10T22:00", valid_until: "2026-11-30T06:00", timezone: "Asia/Seoul",
  scope_rules: [
    { selector_type: "domain", value: "shop.naru.example", access_level: "active_test", include_subdomains: true, source_reference: "" },
    { selector_type: "domain", value: "admin.naru.example", access_level: "excluded", include_subdomains: false, source_reference: "" },
  ],
  action_rules: ["passive_recon", "port_scan", "vulnerability_scan", "web_api_test", "credential_testing", "credential_spraying", "exploit_execution", "code_execution", "privilege_escalation", "lateral_movement", "persistence", "configuration_change", "sensitive_data_read", "data_exfiltration", "service_disruption"].map((action) => ({ action, decision: action === "persistence" ? "deny" : "allow" })),
  operational_limits: { requests_per_second: 5, concurrency: 2, timeout_seconds: 30, window_notes: "" },
  credential_policy: { use: "provided_only", storage: "encrypted" }, data_policy: { viewing: "proof_only", storage: "redacted", export: "deny", retention_days: 30 },
  approval_policy: { scope_expansion: "require_approval", emergency_contact: "" }, stop_conditions: [],
};
const now = new Date("2026-11-12T00:00");
const texts = (policy) => findProblems(policy, now).map((problem) => `${problem.level}:${problem.section}:${problem.text}`);

assert.deepEqual(findProblems(good, now), [], "a sound RoE has no problems");

const empty = { ...good, company_id: "", label: " ", valid_from: "", scope_rules: [{ ...good.scope_rules[0], value: "" }], action_rules: [] };
const found = texts(empty);
assert.ok(found.includes("error:basic:회사 식별자를 입력하세요"));
assert.ok(found.includes("error:basic:RoE 이름을 입력하세요"), "the label is named");
assert.ok(found.includes("error:basic:유효 시작과 종료가 필요합니다"));
assert.ok(found.includes("error:targets:허용 대상이 하나도 없습니다"));
assert.ok(found.includes("warning:targets:값이 빈 대상은 무시됩니다"));
assert.ok(found.includes("error:actions:행위 규칙이 하나도 없습니다"));
assert.ok(findProblems(empty, now)[0].level === "error", "errors come before warnings");
assert.deepEqual(findProblems(empty, now).find((problem) => problem.text === "회사 식별자를 입력하세요").fields, ["company_id"]);
assert.deepEqual(findProblems(empty, now).find((problem) => problem.text === "유효 시작과 종료가 필요합니다").fields, ["valid_from"]);
assert.deepEqual(findProblems({ ...good, valid_until: "2026-11-09T00:00" }, now).find((problem) => problem.text === "유효 종료는 시작보다 뒤여야 합니다").fields, ["valid_until"]);

assert.ok(texts({ ...good, valid_until: "2026-11-09T00:00" }).includes("error:basic:유효 종료는 시작보다 뒤여야 합니다"));
assert.ok(texts({ ...good, valid_until: "2026-11-11T00:00" }).includes("warning:basic:유효 기간이 이미 끝났습니다"));
assert.ok(texts({ ...good, scope_rules: [...good.scope_rules, good.scope_rules[0]] }).includes("warning:targets:shop.naru.example가 두 번 있습니다"));
assert.ok(texts({ ...good, action_rules: good.action_rules.slice(0, 10) }).includes("warning:actions:규칙이 없는 행위 5개는 차단됩니다"));

// a target's rule cannot undo a deny of the RoE, and an excluded target has no use for one
assert.ok(texts({ ...good, scope_rules: [{ ...good.scope_rules[0], actions: { persistence: "allow" } }, good.scope_rules[1]] }).some((text) => text.includes("대상별 규칙으로 풀 수 없습니다")));
assert.ok(texts({ ...good, scope_rules: [good.scope_rules[0], { ...good.scope_rules[1], actions: { port_scan: "deny" } }] }).some((text) => text.includes("제외 대상 admin.naru.example의 행위별 규칙은 쓰이지 않습니다")));

// exceptions that would do nothing
const exc = (patch) => ({ id: "x", effect: "allow", target: "shop.naru.example", action: "exploit_execution", from: "2026-11-01T00:00", until: "2026-12-01T00:00", memo: "", author: "", ...patch });
assert.deepEqual(texts({ ...good, exceptions: [exc({})] }), [], "a live exception on an allowed target is fine");
assert.ok(texts({ ...good, exceptions: [exc({ until: "2026-11-11T00:00" })] }).some((text) => text.includes("기간이 끝났습니다")));
assert.ok(texts({ ...good, exceptions: [exc({ target: "evil.example" })] }).some((text) => text.includes("허용 대상이 아니라 쓰이지 않습니다")));
assert.ok(texts({ ...good, exceptions: [exc({ action: "persistence" })] }).some((text) => text.includes("금지는 예외로 풀 수 없습니다")));

// a test that no longer passes is an error
const failing = { ...good, test_cases: [{ id: "1", target: "shop.naru.example", action: "web_api_test", expect: "deny", at: "", note: "" }] };
assert.ok(texts(failing).includes("error:tests:테스트 실패 · shop.naru.example · 웹·API 테스트: 기대 차단, 실제 허용"));
console.log("roe problems tests passed");
