import assert from "node:assert/strict";
import { announce, buildNotifications, DEFAULT_PREFS, isUnread, markSeen, pruneSeen, unreadOf } from "./notificationModel.ts";

const alert = (id, ruleId, severity, runId, extra = {}) => ({ id, ruleId, severity, status: "new", event: { runId, scenario: "JS-001", at: `2026-10-30T10:00:${String(id).padStart(2, "0")}Z` }, ...extra });

// Twenty blocked actions and three RoE violations in one Run are one notification each, not twenty-three.
const noisy = [
  ...Array.from({ length: 20 }, (_, index) => alert(index, "gateway.blocked", "info", "run-a")),
  alert(30, "roe.violation", "critical", "run-a"), alert(31, "roe.violation", "critical", "run-a"), alert(32, "roe.violation", "critical", "run-a"),
  alert(40, "goal.reached", "high", "run-a"), alert(41, "goal.reached", "high", "run-b"),
  alert(50, "run.token_budget", "low", "run-b"),
];
const shown = buildNotifications(noisy, DEFAULT_PREFS);
assert.deepEqual(shown.map((item) => [item.ruleId, item.runId, item.count]), [["roe.violation", "run-a", 3], ["goal.reached", "run-b", 1], ["goal.reached", "run-a", 1]],
  "by default only high and critical show, grouped by rule and Run, worst first, then the most recent");
assert.equal(shown[0].lastAt, "2026-10-30T10:00:32Z");
assert.deepEqual(shown[0].alertIds, [30, 31, 32]);

// Level: critical only, or everything.
assert.deepEqual(buildNotifications(noisy, { level: "critical", muted: [] }).map((item) => item.ruleId), ["roe.violation"]);
assert.equal(buildNotifications(noisy, { level: "all", muted: [] }).length, 5);

// A muted rule is silent, whatever its severity.
assert.deepEqual(buildNotifications(noisy, { level: "high", muted: ["goal.reached"] }).map((item) => item.ruleId), ["roe.violation"]);

// Alerts somebody already handled are not notifications.
const handled = [alert(1, "roe.violation", "critical", "run-a", { status: "acknowledged" }), alert(2, "roe.violation", "critical", "run-b", { status: "escalated" }), alert(3, "roe.violation", "critical", "run-c")];
assert.deepEqual(buildNotifications(handled, DEFAULT_PREFS).map((item) => item.runId), ["run-c"]);

// Reading: a read group stays quiet until it grows.
const [first] = shown;
let seen = markSeen({}, shown);
assert.equal(unreadOf(shown, seen).length, 0);
const grown = buildNotifications([...noisy, alert(33, "roe.violation", "critical", "run-a")], DEFAULT_PREFS);
assert.equal(isUnread(grown[0], seen), true, "a fourth violation in the same Run makes it unread again");
assert.equal(unreadOf(grown, seen).length, 1);
assert.deepEqual(unreadOf(shown, {}).length, 3);

// Storage does not keep groups that are gone.
assert.deepEqual(Object.keys(pruneSeen({ ...seen, "old|run-z": 4 }, shown)).sort(), shown.map((item) => item.key).sort());

// Pop-ups: nothing on the first look, then only critical groups that are new, once.
let result = announce(null, shown);
assert.deepEqual(result.fresh, [], "what was there when the console opened is not announced");
result = announce(result.next, shown);
assert.deepEqual(result.fresh, [], "nothing changed");
const more = buildNotifications([...noisy, alert(60, "roe.violation", "critical", "run-c"), alert(61, "goal.reached", "high", "run-c")], DEFAULT_PREFS);
result = announce(result.next, more);
assert.deepEqual(result.fresh.map((item) => item.key), ["roe.violation|run-c"], "a new critical group is announced, a new high one only joins the bell");
assert.deepEqual(announce(result.next, more).fresh, [], "and it is announced once");
assert.equal(first.key, "roe.violation|run-a");

console.log("notification model tests passed");

// RoE violations of different rules in one Run are different notifications: R1 and R3 are not one line.
const roe = (id, codes) => alert(id, "roe.violation", "critical", "run-z", { event: { runId: "run-z", scenario: "JS-001", at: `2026-10-30T11:00:${String(id).padStart(2, "0")}Z`, roeCategories: codes } });
const split = buildNotifications([roe(1, ["R3"]), roe(2, ["R1"]), roe(3, ["R3"])], DEFAULT_PREFS);
assert.deepEqual(split.map((item) => [item.roeCodes.join(","), item.count]).sort(), [["R1", 1], ["R3", 2]]);
console.log("notification RoE grouping tests passed");
