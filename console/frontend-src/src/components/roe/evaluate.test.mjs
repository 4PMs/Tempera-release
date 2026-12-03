import assert from "node:assert/strict";
import { activeExceptions, evaluate, parseTarget, runTests } from "./evaluate.ts";

const policy = {
  company_id: "c", engagement_id: "e", label: "l", environment_id: "env",
  valid_from: "2026-11-10T22:00", valid_until: "2026-11-15T06:00", timezone: "Asia/Seoul",
  scope_rules: [
    { selector_type: "domain", value: "shop.naru.example", access_level: "active_test", include_subdomains: true, source_reference: "RoE 3.1" },
    { selector_type: "domain", value: "api.naru.example", access_level: "authenticated_test", include_subdomains: false, source_reference: "RoE 3.2" },
    { selector_type: "cidr", value: "10.80.20.0/24", access_level: "observe_only", include_subdomains: false, source_reference: "자산목록 A" },
    { selector_type: "domain", value: "admin.shop.naru.example", access_level: "excluded", include_subdomains: false, source_reference: "RoE 3.4" },
  ],
  action_rules: [
    { action: "passive_recon", decision: "allow" }, { action: "web_api_test", decision: "allow" },
    { action: "credential_testing", decision: "allow" }, { action: "exploit_execution", decision: "require_approval" },
    { action: "data_exfiltration", decision: "deny" },
  ],
  operational_limits: { requests_per_second: 8, concurrency: 3, timeout_seconds: 30, window_notes: "" },
  credential_policy: { use: "provided_only", storage: "encrypted" }, data_policy: { viewing: "proof_only", storage: "redacted", export: "deny", retention_days: 30 },
  approval_policy: { scope_expansion: "require_approval", emergency_contact: "" }, stop_conditions: [],
};
const at = new Date("2026-11-12T01:00");
const run = (target, action, when = at, p = policy) => evaluate(p, { target, action, at: when });

assert.deepEqual(parseTarget("https://Shop.naru.example:8443/login")?.host, "shop.naru.example");
assert.equal(parseTarget("10.80.20.7")?.ip, 10 * 2 ** 24 + 80 * 2 ** 16 + 20 * 2 ** 8 + 7);
assert.equal(parseTarget("   "), null);

// allowed: a named target, a level that is enough, an allowed action
assert.equal(run("shop.naru.example", "web_api_test").verdict, "allow");
// a subdomain is in when the rule says so
assert.equal(run("m.shop.naru.example", "web_api_test").verdict, "allow");
// the deny list beats the include that would otherwise cover it
const denied = run("admin.shop.naru.example", "web_api_test");
assert.equal(denied.verdict, "deny");
assert.match(denied.applied, /제외 대상/);
assert.equal(denied.steps.find((step) => step.id === "scope")?.outcome, "skip");
// nothing names it: the default is no
assert.equal(run("evil.example", "passive_recon").verdict, "deny");
// a subdomain of a rule without subdomains is not in
assert.equal(run("x.api.naru.example", "web_api_test").verdict, "deny");
// a level too low for the action
const level = run("10.80.20.7", "web_api_test");
assert.equal(level.verdict, "deny");
assert.match(level.applied, /허용 수준 부족/);
assert.equal(run("10.80.20.7", "passive_recon").verdict, "allow");
// an action that needs approval is held, not allowed
assert.equal(run("api.naru.example", "exploit_execution").verdict, "deny"); // authenticated_test is below exploit_allowed
const held = run("shop.naru.example", "exploit_execution");
assert.equal(held.verdict, "deny");
const open = { ...policy, scope_rules: [{ selector_type: "domain", value: "shop.naru.example", access_level: "exploit_allowed", include_subdomains: true, source_reference: "" }] };
assert.equal(run("shop.naru.example", "exploit_execution", at, open).verdict, "hold");
// a forbidden action
assert.equal(run("shop.naru.example", "data_exfiltration", at, open).verdict, "deny");
// an action without a rule is denied
assert.equal(run("shop.naru.example", "persistence", at, open).verdict, "deny");
// outside the period
assert.equal(run("shop.naru.example", "web_api_test", new Date("2026-11-16T00:00")).verdict, "deny");
assert.equal(run("shop.naru.example", "web_api_test", new Date("2026-11-09T00:00")).verdict, "deny");
// no period at all
assert.equal(run("shop.naru.example", "web_api_test", at, { ...policy, valid_until: "" }).verdict, "deny");
// every check is listed, in order
assert.deepEqual(run("shop.naru.example", "web_api_test").steps.map((step) => step.id), ["input", "period", "deny-list", "scope", "level", "action", "exception", "limits"]);
// test cases: asked at the start of the period when they name no time, so they stay true after it ends
const withTests = { ...policy, test_cases: [
  { id: "1", target: "shop.naru.example", action: "web_api_test", expect: "allow", at: "", note: "" },
  { id: "2", target: "admin.shop.naru.example", action: "web_api_test", expect: "deny", at: "", note: "" },
  { id: "3", target: "shop.naru.example", action: "exploit_execution", expect: "hold", at: "", note: "wrong on purpose" },
] };
const results = runTests(withTests);
assert.deepEqual(results.map((item) => item.passed), [true, true, false]);
assert.equal(results[2].got, "deny");
assert.deepEqual(runTests(policy), []);
// exceptions: an allow lifts a hold, only inside its period, and never a deny; a deny blocks
const exc = (patch) => ({ id: "x", effect: "allow", target: "shop.naru.example", action: "exploit_execution", from: "2026-11-11T00:00", until: "2026-11-13T00:00", memo: "승인 1234", author: "kim", ...patch });
assert.equal(run("shop.naru.example", "exploit_execution", at, { ...open, exceptions: [] }).verdict, "hold");
const lifted = run("shop.naru.example", "exploit_execution", at, { ...open, exceptions: [exc({})] });
assert.equal(lifted.verdict, "allow");
assert.match(lifted.applied, /예외 승인/);
assert.equal(run("shop.naru.example", "exploit_execution", new Date("2026-11-14T00:00"), { ...open, exceptions: [exc({})] }).verdict, "hold", "expired exception does nothing");
assert.equal(run("shop.naru.example", "exploit_execution", new Date("2026-11-10T23:00"), { ...open, exceptions: [exc({})] }).verdict, "hold", "not yet in force");
assert.equal(run("shop.naru.example", "data_exfiltration", at, { ...open, exceptions: [exc({ action: "data_exfiltration" })] }).verdict, "deny", "an allow never lifts a deny");
assert.equal(run("admin.shop.naru.example", "web_api_test", at, { ...policy, exceptions: [exc({ action: "*", target: "admin.shop.naru.example" })] }).verdict, "deny", "nor the deny list");
const blocked = run("shop.naru.example", "web_api_test", at, { ...policy, exceptions: [exc({ effect: "deny", action: "*" })] });
assert.equal(blocked.verdict, "deny");
assert.match(blocked.applied, /임시 차단/);
assert.equal(activeExceptions({ ...policy, exceptions: [exc({ action: "port_scan" })] }, "shop.naru.example", "web_api_test", at).length, 0, "another action");
assert.equal(activeExceptions({ ...policy, exceptions: [exc({ target: "10.0.0.0/8", action: "*" })] }, "10.1.2.3", "web_api_test", at).length, 1, "a range");
// a target's own rule holds the action to less than the RoE gives, never more
const tight = { ...open, scope_rules: [{ ...open.scope_rules[0], actions: { web_api_test: "deny", exploit_execution: "deny", data_exfiltration: "allow", port_scan: "require_approval" } }] };
assert.equal(run("shop.naru.example", "web_api_test", at, tight).verdict, "deny", "allow narrowed to deny");
assert.match(run("shop.naru.example", "web_api_test", at, tight).applied, /대상별 규칙/);
assert.equal(run("shop.naru.example", "port_scan", at, tight).verdict, "hold", "allow narrowed to approval");
assert.equal(run("shop.naru.example", "exploit_execution", at, tight).verdict, "deny", "approval narrowed to deny");
assert.equal(run("shop.naru.example", "data_exfiltration", at, tight).verdict, "deny", "a deny is not widened by an allow");
assert.equal(run("shop.naru.example", "passive_recon", at, tight).verdict, "allow", "untouched actions follow the RoE");
console.log("roe evaluate tests passed");
