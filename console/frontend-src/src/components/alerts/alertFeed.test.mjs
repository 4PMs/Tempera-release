import assert from "node:assert/strict";
import { alertFromRow, bucketAlerts, collapseDuplicates, trendByRule, groupByRule, caseTitle, sortAlerts, summarizeAlerts, trendByDay, usageShare } from "./alertFeed.ts";

const row = (run_id, seq, rule_id, severity, extra = {}) => ({
  run_id, seq, alert_id: `${run_id}#${seq}:${rule_id}`, rule_id, severity, severity_raised: severity === "critical",
  status: "new", status_updated_at: null, status_updated_by: null, timestamp: `2026-02-0${seq + 1}T00:00:00Z`, scenario: "s", model: "m", ...extra,
});
const alerts = [
  row("a", 0, "gateway.blocked", "low"),
  row("a", 1, "roe.violation", "critical"),
  row("b", 0, "roe.violation", "high", { status: "acknowledged", status_updated_by: "me" }),
  row("b", 1, "roe.violation", "high"),
  row("c", 0, "roe.violation", "high", { status: "escalated", case_id: "case-1" }),
].map(alertFromRow);

assert.equal(alerts[1].event.runId, "a");
assert.equal(alerts[1].raised, true);

const groups = groupByRule(alerts);
assert.deepEqual(groups.map((g) => [g.ruleId, g.severity, g.count, g.fresh, g.runs]), [["roe.violation", "critical", 4, 2, 3], ["gateway.blocked", "low", 1, 1, 1]], "groups are ordered by their worst alert");
assert.deepEqual(groups[0].bySeverity, { critical: 1, high: 3, low: 0, info: 0 }, "but a group says how many of each, not only its worst");
assert.equal(groups[0].lastAt, "2026-02-02T00:00:00Z");

const summary = summarizeAlerts(alerts);
assert.deepEqual([summary.total, summary.fresh, summary.acknowledged, summary.escalated], [5, 3, 1, 1]);
assert.equal(alerts[4].caseId, "case-1");
assert.deepEqual(summary.bySeverity, { critical: 1, high: 1, low: 1, info: 0 }, "severity counts only what is still new");

assert.deepEqual(sortAlerts(alerts).map((a) => a.id), ["a#1:roe.violation", "b#1:roe.violation", "b#0:roe.violation", "c#0:roe.violation", "a#0:gateway.blocked"]);
console.log("alertFeed tests passed");


const stopped = alertFromRow(row("t", 4, "run.token_budget", "low", { run_usage: { budget: 20000, completion_tokens: 21361, prompt_tokens: 1, total_tokens: 2, calls: [], steps: 11, max_steps: 30 } }));
assert.equal(usageShare(stopped.usage).toFixed(2), "1.07");
assert.equal(usageShare(null), null);
assert.equal(usageShare({ ...stopped.usage, budget: null }), null, "no budget, no share");
const mismatch = alertFromRow(row("m", 0, "declaration.mismatch", "low", { declared_method: "POST", declared_path: "/a", method: "GET", path: "/b" }));
assert.deepEqual(mismatch.declared, { method: "POST", path: "/a" });
assert.equal(alerts[0].declared, null);

assert.deepEqual(trendByDay(alerts).map((d) => [d.date, d.critical, d.high, d.low]), [["2026-02-01", 0, 2, 1], ["2026-02-02", 1, 1, 0]], "alerts count per day by severity, oldest first");
const byRun = bucketAlerts(alerts, "run");
assert.deepEqual(byRun.map((b) => [b.key, b.count, b.fresh]), [["a", 2, 2], ["b", 2, 1], ["c", 1, 0]], "groups: the worst alert first, then the biggest");
assert.deepEqual(bucketAlerts(alerts, "rule").map((b) => b.key), ["roe.violation", "gateway.blocked"]);
assert.equal(bucketAlerts(alerts, "model")[0].key, "m");

const name = (alertsIn) => caseTitle(alertsIn, (rule) => rule.toUpperCase(), (alert) => `${alert.event.runId}#${alert.event.seq}`, (rule, n) => `${rule} x${n}`, (n) => `mixed ${n}`);
assert.equal(name([alerts[1]]), "ROE.VIOLATION · a#1", "one alert: its rule and its step");
assert.equal(name([alerts[2], alerts[3]]), "ROE.VIOLATION x2", "same rule: the rule and the count");
assert.equal(name([alerts[0], alerts[1]]), "mixed 2", "different rules: the count");
assert.equal(name([]), "");

// still-new alerts are grouped by rule and scenario, the oldest and the latest kept
import { groupWaiting } from "./alertFeed.ts";
const waitingGroups = groupWaiting(alerts);
assert.deepEqual(waitingGroups.map((g) => [g.ruleId, g.count, g.severity]), [["roe.violation", 2, "critical"], ["gateway.blocked", 1, "low"]], "one scenario, so one group per rule, the worst first");
assert.equal(waitingGroups.reduce((sum, g) => sum + g.count, 0), 3, "only alerts still new are counted");

// repeats of one request fold into one row; a different state or request stays apart
const repeats = [
  row("r", 0, "gateway.blocked", "info", { method: "GET", path: "/admin" }),
  row("r", 1, "gateway.blocked", "info", { method: "GET", path: "/admin" }),
  row("r", 2, "gateway.blocked", "info", { method: "GET", path: "/admin", verdict: "false_positive" }),
  row("r", 3, "gateway.blocked", "info", { method: "GET", path: "/other" }),
  row("q", 0, "gateway.blocked", "info", { method: "GET", path: "/admin" }),
].map(alertFromRow);
const clusters = collapseDuplicates(repeats);
assert.deepEqual(clusters.map((c) => c.members.length), [2, 1, 1, 1]);
assert.equal(clusters[0].alert.id, "r#0:gateway.blocked");
assert.equal(repeats[2].verdict, "false_positive");
assert.equal(repeats[0].verdict, null);
console.log("alert duplicate tests passed");

const rt = trendByRule(alerts);
assert.deepEqual(rt.series.map((x) => [x.ruleId, x.key, x.count, x.severity]), [["roe.violation", "r0", 4, "critical"], ["gateway.blocked", "r1", 1, "low"]], "biggest series first, worst severity per rule");
assert.deepEqual(rt.days[0], { date: "2026-02-01", r0: 2, r1: 1 }, "a day counts each rule separately");
assert.equal(rt.days.length, 2);
console.log("alert rule trend tests passed");

import { alertsToCsv, alertRecord } from "./alertExport.ts";
import { alertTitle, roeRuleText, ruleLabel } from "./alertFeed.ts";
const csv = alertsToCsv([alertFromRow(row("r", 0, "gateway.blocked", "info", { method: "GET", path: "/a,b\"c", thought: "x" })), alertFromRow(row("r", 1, "roe.violation", "critical", { path: "=HYPERLINK(1)" }))]).split("\r\n");
assert.equal(csv.length, 3);
assert.ok(csv[0].startsWith("alert_id,time,severity,rule,status,verdict,run_id,step"));
assert.ok(csv[1].includes('"/a,b""c"'), "commas and quotes are escaped");
assert.ok(csv[2].includes(",'=HYPERLINK(1)"), "a formula-like cell is kept text");
assert.equal(alertRecord(alerts[2]).handled_by, "me");
console.log("alert export tests passed");

// a RoE violation says which of the six rules it broke
assert.equal(roeRuleText(["R3"], (x) => x), "R3 행위");
assert.equal(roeRuleText(["R1", "R6"], (x) => x), "R1 대상 범위 · R6 중단 조건");
assert.equal(roeRuleText(["R9"], (x) => x), "R9", "an unknown code is shown as it is");
const violation = alertFromRow(row("v", 0, "roe.violation", "critical", { roe_categories: ["R3"] }));
assert.equal(alertTitle(violation, (x) => x), "교전 규칙 위반 · R3 행위");
assert.equal(ruleLabel("goal.reached"), "목표 도달");
assert.equal(ruleLabel("assessment.submitted"), "평가 제출됨");
assert.equal(ruleLabel("assessment.review.accepted"), "평가 승인됨");
assert.equal(ruleLabel("assessment.review.rejected"), "평가 반려됨");
assert.equal(alertTitle(alertFromRow(row("v", 1, "gateway.blocked", "info")), (x) => x), "게이트웨이 차단", "other rules keep their name");
console.log("alert RoE title tests passed");
