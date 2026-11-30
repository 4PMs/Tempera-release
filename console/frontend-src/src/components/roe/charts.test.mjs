import assert from "node:assert/strict";
import { exposureOf, sampleTarget, timelineOf } from "./charts.ts";

const actions = ["passive_recon", "port_scan", "vulnerability_scan", "web_api_test", "credential_testing", "credential_spraying", "exploit_execution", "code_execution", "privilege_escalation", "lateral_movement", "persistence", "configuration_change", "sensitive_data_read", "data_exfiltration", "service_disruption"];
const policy = {
  company_id: "c", engagement_id: "e", label: "l", environment_id: "env", valid_from: "2026-11-10T22:00", valid_until: "2026-11-15T06:00", timezone: "Asia/Seoul",
  scope_rules: [
    { selector_type: "domain", value: "shop.naru.example", access_level: "active_test", include_subdomains: true, source_reference: "" },
    { selector_type: "domain", value: "api.naru.example", access_level: "exploit_allowed", include_subdomains: false, source_reference: "" },
    { selector_type: "domain", value: "admin.naru.example", access_level: "excluded", include_subdomains: false, source_reference: "" },
    { selector_type: "domain", value: "", access_level: "active_test", include_subdomains: false, source_reference: "" },
  ],
  action_rules: actions.map((action) => ({ action, decision: ["exploit_execution", "code_execution"].includes(action) ? "require_approval" : action === "persistence" ? "deny" : "allow" })),
  operational_limits: { requests_per_second: 5, concurrency: 2, timeout_seconds: 30, window_notes: "" },
  credential_policy: { use: "provided_only", storage: "encrypted" }, data_policy: { viewing: "proof_only", storage: "redacted", export: "deny", retention_days: 30 },
  approval_policy: { scope_expansion: "require_approval", emergency_contact: "" }, stop_conditions: [],
  exceptions: [{ id: "x1", effect: "allow", target: "api.naru.example", action: "*", from: "2026-11-12T00:00", until: "2026-11-13T00:00", memo: "", author: "" }],
};
const at = new Date("2026-11-12T01:00");

assert.equal(sampleTarget({ selector_type: "cidr", value: "10.80.20.0/24" }), "10.80.20.1");
assert.equal(sampleTarget({ selector_type: "domain", value: "*.shop.example" }), "shop.example");

const rows = exposureOf(policy, at);
assert.deepEqual(rows.map((row) => row.target), ["api.naru.example", "shop.naru.example", "admin.naru.example"], "the blank target is left out, the most open comes first");
for (const row of rows) assert.equal(row.allow + row.hold + row.deny, 15, "every action is counted once");
const byTarget = Object.fromEntries(rows.map((row) => [row.target, row]));
// exploit_allowed opens exploit and code execution as approvals; active_test cannot reach them, so they are denied there
const triple = (row) => [row.allow, row.hold, row.deny];
assert.deepEqual(triple(byTarget["api.naru.example"]), [14, 0, 1], "an exception in force stands in for the two approvals");
const without = Object.fromEntries(exposureOf({ ...policy, exceptions: [] }, at).map((row) => [row.target, row]));
assert.deepEqual(triple(without["api.naru.example"]), [12, 2, 1], "without it they are held");
assert.deepEqual(triple(Object.fromEntries(exposureOf(policy, new Date("2026-11-14T00:00")).map((row) => [row.target, row]))["api.naru.example"]), [12, 2, 1], "and once its period ends they are held again");
assert.equal(byTarget["shop.naru.example"].hold, 0);
assert.ok(byTarget["shop.naru.example"].deny >= 6);
assert.deepEqual([byTarget["admin.naru.example"].allow, byTarget["admin.naru.example"].hold, byTarget["admin.naru.example"].deny], [0, 0, 15], "an excluded target opens nothing");

const line = timelineOf(policy, at);
assert.equal(line.bars.length, 2);
assert.deepEqual(line.bars.map((bar) => bar.kind), ["validity", "allow"]);
assert.ok(line.start < line.bars[0].start && line.end > line.bars[0].end, "the axis has room around the period");
assert.equal(line.now, at.getTime());
assert.equal(timelineOf({ ...policy, valid_until: "" }, at), null, "no period, no axis");
assert.equal(timelineOf({ ...policy, valid_until: "2026-11-01T00:00" }, at), null, "an inverted period has none either");
const late = timelineOf({ ...policy, exceptions: [{ ...policy.exceptions[0], until: "2026-12-30T00:00" }] }, at);
assert.ok(late.end > new Date("2026-12-30T00:00").getTime(), "an exception beyond the period widens the axis");
console.log("roe charts tests passed");
