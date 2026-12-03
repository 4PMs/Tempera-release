import assert from "node:assert/strict";
import { diffPolicies } from "./diff.ts";

const base = {
  company_id: "c", engagement_id: "e", label: "나루 점검", environment_id: "env", valid_from: "2026-11-10T22:00", valid_until: "2026-11-15T06:00", timezone: "Asia/Seoul",
  scope_rules: [
    { selector_type: "domain", value: "shop.naru.example", access_level: "active_test", include_subdomains: true, source_reference: "" },
    { selector_type: "domain", value: "admin.naru.example", access_level: "excluded", include_subdomains: false, source_reference: "" },
  ],
  action_rules: [{ action: "exploit_execution", decision: "require_approval" }, { action: "persistence", decision: "deny" }],
  operational_limits: { requests_per_second: 8, concurrency: 3, timeout_seconds: 30, window_notes: "" },
  credential_policy: { use: "provided_only", storage: "encrypted" }, data_policy: { viewing: "proof_only", storage: "redacted", export: "deny", retention_days: 30 },
  approval_policy: { scope_expansion: "require_approval", emergency_contact: "" }, stop_conditions: ["결제 장애"],
};

assert.deepEqual(diffPolicies(undefined, base), [], "a first version changes nothing");
assert.deepEqual(diffPolicies(base, structuredClone(base)), [], "the same version differs in nothing");

const next = structuredClone(base);
next.valid_until = "2026-11-30T06:00";
next.scope_rules[0].access_level = "exploit_allowed";
next.scope_rules.push({ selector_type: "domain", value: "api.naru.example", access_level: "authenticated_test", include_subdomains: false, source_reference: "" });
next.scope_rules = next.scope_rules.filter((rule) => rule.value !== "admin.naru.example");
next.action_rules[0].decision = "allow";
next.operational_limits.requests_per_second = 5;
next.scope_rules[0].actions = { web_api_test: "deny" };
const changes = diffPolicies(base, next);
const find = (item) => changes.find((change) => change.item === item);
assert.deepEqual(find("유효 종료"), { item: "유효 종료", from: "2026-11-15T06:00", to: "2026-11-30T06:00" });
assert.equal(find("대상 shop.naru.example").to, "shop.naru.example · 익스플로잇 허용");
assert.equal(find("대상 추가").to, "api.naru.example · 인증 테스트");
assert.equal(find("대상 삭제").from, "admin.naru.example · 명시적 제외");
assert.deepEqual(find("행위 익스플로잇 실행"), { item: "행위 익스플로잇 실행", from: "사전 승인", to: "허용" });
assert.deepEqual(find("초당 요청"), { item: "초당 요청", from: "8", to: "5" });
assert.deepEqual(find("대상 shop.naru.example · 웹·API 테스트"), { item: "대상 shop.naru.example · 웹·API 테스트", from: "전체 규칙", to: "금지" });
assert.equal(changes.length, 7);
console.log("roe diff tests passed");
