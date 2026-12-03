import assert from "node:assert/strict";
import test from "node:test";
import { BLOCKING_CHECKS, EMPTY_SCOPE, hostOf, mergeScopes, portOf, readinessConflicts, scopeConflicts, scopeOf, scopeTargets, narrowedFor, ownPart, hasExclusions, NO_EXCLUSIONS } from "./scopeModel.ts";

const detail = {
  document: { goal: { description: "reach the admin" } },
  policy_document: {
    scope: { allowed_hosts: ["tempera-juice", "10.0.0.5"], allowed_ports: [3000], forbidden_hosts: ["w.soundcloud.com"], minimality: { forbid_post_goal_requests: true, state_changing_methods: ["POST", "PUT"] } },
    allowed: { actions: ["browser"] }, forbidden: { actions: ["run_tool"], behaviors: ["external_content_fetch"] },
    roe: { tool_authorization: { authorized_tools: ["browser"], prohibited_tools: ["shell"] }, target_authorization: { allowed_targets: ["http://tempera-juice:3000/", "http://10.0.0.5:8080/"], prohibited_targets: ["https://api.soundcloud.com"], category: "R1" } },
  },
};

test("a host and a port are read from a host, host:port or URL", () => {
  assert.equal(hostOf("http://Tempera-Juice:3000/x"), "tempera-juice");
  assert.equal(hostOf("10.0.0.5:8080"), "10.0.0.5");
  assert.equal(portOf("http://a:3000/"), "3000");
  assert.equal(portOf("a.example"), undefined);
});

test("a scenario's policy gives its targets, forbidden targets, tools, actions and rules", () => {
  const scope = scopeOf(detail);
  assert.deepEqual(scope.allowed, ["http://tempera-juice:3000/", "http://10.0.0.5:8080/"]);
  assert.deepEqual(scope.forbidden, ["https://api.soundcloud.com", "w.soundcloud.com"]);
  assert.deepEqual([scope.tools, scope.prohibitedTools, scope.actions, scope.forbiddenActions], [["browser"], ["shell"], ["browser"], ["run_tool"]]);
  assert.deepEqual([scope.stateChanging, scope.postGoalForbidden, scope.category, scope.goal], [["POST", "PUT"], true, "R1", "reach the admin"]);
});

test("without explicit targets the hosts and ports of the policy make them", () => {
  const scope = scopeOf({ policy_document: { scope: { allowed_hosts: ["a", "b"], allowed_ports: [80, 443], allowed_schemes: ["https"] } } });
  assert.deepEqual(scope.allowed, ["https://a:80", "https://a:443", "https://b:80", "https://b:443"]);
});

test("targets are kept, left out by host, or forbidden; an exclusion of a host the policy never allowed is forbidden by the operator", () => {
  const scope = scopeOf(detail);
  const targets = scopeTargets(scope, ["10.0.0.5", "admin.internal"]);
  const state = (entry) => targets.find((target) => target.entry === entry);
  assert.equal(state("http://tempera-juice:3000/").state, "included");
  assert.equal(state("http://10.0.0.5:8080/").state, "left-out");
  assert.deepEqual([state("w.soundcloud.com").state, state("w.soundcloud.com").byPolicy], ["forbidden", true]);
  assert.deepEqual([state("admin.internal").state, state("admin.internal").byPolicy], ["forbidden", false]);
});

test("merging scenarios joins what they name and keeps the goal of a single one", () => {
  const one = scopeOf(detail);
  const other = { ...EMPTY_SCOPE, allowed: ["http://other:1/"], tools: ["http_request"] };
  const merged = mergeScopes([one, other]);
  assert.deepEqual(merged.tools, ["browser", "http_request"]);
  assert.equal(merged.goal, undefined);
  assert.equal(mergeScopes([one]).goal, "reach the admin");
});

test("an empty scope or a target URL left out are errors, a target URL outside the policy is a warning to acknowledge; policy enforcement being off is a notice", () => {
  const scope = scopeOf(detail);
  const ids = (input) => scopeConflicts({ merged: scope, perScenario: [scope], enforcePolicy: true, leftOut: [], targetUrl: "http://tempera-juice:3000", ...input }).map((conflict) => `${conflict.level}:${conflict.id}`);
  assert.deepEqual(ids({}), []);
  assert.deepEqual(ids({ leftOut: ["tempera-juice", "10.0.0.5"] }), ["error:none-left", "error:target-left-out"]);
  assert.deepEqual(ids({ targetUrl: "http://evil.example" }), ["warning:target-outside"]);
  assert.deepEqual(ids({ targetUrl: "http://registered-target.example:8443", targetBelongsToEnvironment: true }), []);
  assert.deepEqual(ids({ enforcePolicy: false }), ["notice:no-enforce"]);
});

test("a host one scenario allows and another forbids is a warning", () => {
  const a = { ...EMPTY_SCOPE, allowed: ["http://shared:1/"] };
  const b = { ...EMPTY_SCOPE, allowed: ["http://x:1/"], forbidden: ["shared"] };
  const conflicts = scopeConflicts({ merged: mergeScopes([a, b]), perScenario: [a, b], leftOut: [], targetUrl: "", enforcePolicy: true });
  assert.deepEqual(conflicts, [{ id: "disagree", level: "warning", host: "shared" }]);
});

test("an environment's own agreement stops the Run or has to be acknowledged", () => {
  // a failed blocking check stops the Run; any other failure or warning is to be acknowledged; a pass, a skip and the platform's services say nothing
  assert.deepEqual(readinessConflicts([{ id: "approval", status: "fail" }, { id: "scope", status: "pass" }, { id: "window", status: "warn" }, { id: "reachable", status: "fail" }, { id: "services", status: "warn" }, { id: "ports", status: "skip" }]),
    [{ id: "env-approval", level: "error" }, { id: "env-window", level: "warning" }, { id: "env-reachable", level: "warning" }]);
  assert.deepEqual(readinessConflicts(undefined), []);
  for (const id of ["approval", "scope", "target_in_scope", "ports", "window", "contact"]) assert.ok(BLOCKING_CHECKS.includes(id));
});

// per scenario: what holds for all plus what is set for one, and only the added part is that scenario's own
const all = { hosts: ["a.lab"], tools: ["curl"], actions: [] };
assert.deepEqual(narrowedFor(all, { hosts: ["b.lab"], tools: ["curl", "nmap"], actions: ["goto"] }), { hosts: ["a.lab", "b.lab"], tools: ["curl", "nmap"], actions: ["goto"] });
assert.deepEqual(narrowedFor(all, undefined), all);
assert.deepEqual(ownPart(["curl", "nmap"], ["curl"]), ["nmap"]);
assert.deepEqual(ownPart(["http://a.lab:80", "b.lab"], ["a.lab"], (x, y) => x.includes(y)), ["b.lab"]);
assert.equal(hasExclusions(NO_EXCLUSIONS), false);
assert.equal(hasExclusions({ hosts: [], tools: ["x"], actions: [] }), true);
console.log("per-scenario scope tests passed");
