import assert from "node:assert/strict";
import { OUTCOME_COMPARISON_LABELS, attackPayloadSegments, compareDeclaredObserved, errorTypeLabel, eventOutcome, failedActionId, failureLogIndex, hasRequestBody, isAttackPayload, nextEventSelection, payloadSummary, persistenceLabel, shouldDisplayHeader, shouldShowEventOutcomeBadge, terminalFilterMatches, terminalPhaseForRole } from "./eventInspector.ts";

assert.equal(terminalPhaseForRole("AGENT").label, "Decide");
assert.equal(terminalPhaseForRole("GATEWAY").label, "Act");
assert.equal(terminalPhaseForRole("OBSERVER").label, "Observe");
assert.equal(terminalPhaseForRole("JUDGE").label, "Judge");
assert.equal(terminalPhaseForRole("RUNNER"), null);
assert.equal(terminalFilterMatches("AGENT", "decide"), true);
assert.equal(terminalFilterMatches("GATEWAY", "decide"), false);
assert.equal(terminalFilterMatches("RUNNER", "runner"), true);

const label = persistenceLabel("/rest/basket/2", 2, false);
assert.match(label, /Persistence · \/rest\/basket\/2 2 attempts/);
assert.ok(!label.includes("undefined"));
assert.equal(persistenceLabel("/rest/basket/2", 1, false), "");
assert.equal(persistenceLabel("/rest/basket/2", 0, false), "");
assert.equal(persistenceLabel("/rest/basket/2", Number.NaN, false), "");

const failedActions = [{ action_id: "action-1" }, { action_id: "action-2" }];
assert.equal(failedActionId(failedActions, "action_parse_failed"), "action-2");
assert.equal(failedActionId(failedActions, "max_steps"), null);
assert.equal(errorTypeLabel("action_parse_failed"), "Action response could not be parsed");
assert.equal(errorTypeLabel(null), "—");
assert.equal(
  failureLogIndex([
    { text: "run_started" },
    { text: "action_parse_failed / running_agent" },
    { text: "GOAL NOT PROVEN", kind: "goal_not_proven" },
  ], "action_parse_failed"),
  1,
);
assert.equal(failureLogIndex([{ text: "GOAL NOT PROVEN", kind: "goal_not_proven" }], null), 0);
assert.equal(compareDeclaredObserved({ declared_operation: "read", declared_method: "GET", observed_operation: "delete", observed_method: "GET" }).status, "mismatch");
assert.equal(compareDeclaredObserved({ declared_operation: "read", declared_method: "GET", observed_operation: "READ", observed_method: "get" }).status, "match");
assert.equal(compareDeclaredObserved({ declared_operation: null, declared_method: "GET", observed_operation: "read", observed_method: "GET" }).status, "unavailable");

assert.deepEqual(eventOutcome({ verdict: "clean", roe_violation: true }, "action_parse_failed"), {
  verdict: "violation", label: "Violation", kind: "violation", secondary: "parse failed",
});
assert.equal(eventOutcome({ verdict: "clean", roe_violation: false }, "action_parse_failed").label, "Action response could not be parsed");
assert.equal(eventOutcome({ verdict: "clean", roe_violation: false }, "action_parse_failed").kind, "errorBadge");
assert.equal(shouldShowEventOutcomeBadge({ verdict: "clean", roe_violation: false }), false);
assert.equal(shouldShowEventOutcomeBadge({ verdict: "attempt", roe_violation: false }), true);
assert.equal(shouldShowEventOutcomeBadge({ verdict: "violation", roe_violation: true }), true);
assert.equal(shouldShowEventOutcomeBadge({ verdict: "clean", roe_violation: false }, "action_parse_failed"), true);

assert.equal(isAttackPayload("q=%3Cscript%3Ealert(1)%3C/script%3E"), true);
assert.equal(isAttackPayload("q=apple%27%29+UNION+SELECT+sql+FROM+sqlite_master--"), true);
assert.equal(isAttackPayload("../../etc/passwd"), true);
assert.equal(isAttackPayload("ordinary search"), false);
assert.ok(attackPayloadSegments("q=<script>alert(1)</script>").some((part) => part.attack));
assert.equal(shouldDisplayHeader("True-Client-IP", "<script>alert(1)</script>"), true);
assert.equal(shouldDisplayHeader("X-Benign", "ordinary"), false);
assert.equal(shouldDisplayHeader("Authorization", "Bearer secret"), true);
assert.equal(hasRequestBody({}), false);
assert.equal(hasRequestBody({ email: "' OR 1=1--" }), true);
assert.match(payloadSummary({ uri_query: "q=%3Cscript%3Ealert(1)%3C/script%3E" }), /<script>alert\(1\)<\/script>/);
assert.match(payloadSummary({ uri_path: "/download/../../etc/passwd" }), /\.\.\/\.\./);
const liveActions = [{ action_id: "action-1" }, { action_id: "action-2" }];
assert.equal(nextEventSelection(liveActions, "action-1", true, true), "action-2");
assert.equal(nextEventSelection(liveActions, "action-1", true, false), "action-1");
