import assert from "node:assert/strict";
import { parsePolicyJson } from "./policyJson.ts";

const good = {
  label: "나루 점검", valid_from: "2026-11-10T22:00",
  scope_rules: [{ selector_type: "domain", value: "shop.naru.example", access_level: "active_test" }],
  action_rules: [{ action: "persistence", decision: "deny" }],
  operational_limits: { requests_per_second: 5 }, stop_conditions: ["결제 장애"], unknown_field: 1,
};
const ok = parsePolicyJson(JSON.stringify(good));
assert.equal(ok.error, "");
assert.equal(ok.value.label, "나루 점검");
assert.equal("unknown_field" in ok.value, false, "fields a RoE does not have are left out");
assert.equal(ok.value.scope_rules[0].include_subdomains, false, "a missing flag is filled, not left undefined");

assert.match(parsePolicyJson("{").error, /읽지 못했습니다/);
assert.match(parsePolicyJson("[]").error, /객체/);
assert.match(parsePolicyJson(JSON.stringify({ scope_rules: [{ value: "x" }] })).error, /scope_rules\[0\]/);
assert.match(parsePolicyJson(JSON.stringify({ action_rules: [{ action: "persistence", decision: "maybe" }] })).error, /action_rules\[0\]/);
assert.match(parsePolicyJson(JSON.stringify({ label: 3 })).error, /label/);
assert.match(parsePolicyJson(JSON.stringify({ stop_conditions: [1] })).error, /stop_conditions/);
assert.match(parsePolicyJson(JSON.stringify({ operational_limits: [] })).error, /operational_limits/);
console.log("roe policy json tests passed");
