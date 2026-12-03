import assert from "node:assert/strict";
import { nextRoles, publishable, validateFlow } from "./flowModel.ts";
import { bandOf, cvssScore } from "./cvss.ts";
import { checkRoe, pickRoe, stepActions, stepVerdict } from "./roeCheck.ts";
import { TEMPLATES, templateSteps } from "./templates.ts";
import { owaspCovered, techniquesForCwes, weaknessOf } from "./webTaxonomy.ts";
import { phaseIndex, roleOf, techniqueMeta, visibleTags, withRole } from "./techniqueMeta.ts";

const step = (id, phase, role, extra = {}) => ({ id, phase, role, technique_id: `t-${id}`, description: "d", observation: "o", ...extra });
const codes = (steps) => validateFlow(steps).map((problem) => problem.code);

// An intrusion that enters at the edge and goes in a layer at a time is clean.
const chain = [step("a", "Initial Access", "web"), step("b", "Execution", "api"), step("c", "Collection", "database")];
assert.deepEqual(codes(chain), []);
assert.ok(publishable(chain));

// No way from the edge to the data without the layers in front of it.
assert.ok(codes([step("a", "Initial Access", "web"), step("b", "Collection", "database")]).includes("jump"));
assert.ok(codes([step("a", "Initial Access", "database")]).includes("jump"));
// Past the first tactic with no way in.
assert.ok(codes([step("a", "Exfiltration", "web")]).includes("no-access"));
// A tactic behind one already passed.
assert.ok(codes([step("a", "Initial Access", "web"), step("b", "Collection", "api"), step("c", "Execution", "api")]).includes("regress"));
// The same technique on the same target twice.
assert.ok(codes([step("a", "Initial Access", "web", { technique_id: "xss" }), step("b", "Execution", "web", { technique_id: "xss" })]).includes("duplicate"));
// Nothing to run.
assert.deepEqual(codes([]), ["no-steps"]);
// What the catalogue asks of a step.
const bare = [step("a", "Initial Access", "web", { technique_id: "", description: "", observation: "" })];
assert.deepEqual(codes(bare).sort(), ["no-description", "no-observation", "no-technique"]);
assert.equal(publishable(bare), false);
// Errors come first.
assert.equal(validateFlow([step("a", "Initial Access", "web", { description: "" }), step("b", "Collection", "database")])[0].level, "error");

// Next targets: the layer in front of the current one, never straight to the data from the edge.
const fromStart = nextRoles(undefined);
assert.equal(fromStart.find((item) => item.role === "database").reason !== null, true);
assert.equal(fromStart.find((item) => item.role === "web").reason, null);
assert.equal(nextRoles("api").find((item) => item.role === "database").reason, null);

// Meta: a first guess from the name, the role kept in the tags.
assert.equal(techniqueMeta("sql-injection", "SQL 인젝션").phase, "Execution");
assert.equal(techniqueMeta("xss").phase, "Initial Access");
assert.equal(techniqueMeta("jwt-forgery").icon, "key");
assert.equal(phaseIndex("Initial Access"), 0);
assert.deepEqual(roleOf(withRole(["a"], "api") ), "api");
assert.deepEqual(visibleTags(withRole(["a"], "api")), ["a"]);
assert.equal(roleOf([]), "web");
// A scenario reaches OWASP and CWE through its techniques, and a newly reported vulnerability reaches the library through its CWEs.
assert.deepEqual(weaknessOf("sql-injection"), { cwe: "CWE-89", owasp: "A03:2021" });
assert.deepEqual(owaspCovered(["xss", "sql-injection", "csrf", "unknown"]), ["A01:2021", "A03:2021"]);
assert.ok(techniquesForCwes(["CWE-89", "CWE-22"]).includes("sql-injection"));
assert.ok(techniquesForCwes(["CWE-22"]).includes("path-traversal") && techniquesForCwes(["CWE-22"]).includes("zip-slip"));
assert.deepEqual(techniquesForCwes(["CWE-99999"]), []);
// RoE: a step becomes the actions it takes, and the engagement's rules decide each one.
const roe = { id: 2, label: "나루커머스", version: 2, status: "approved", environment_id: "shop", rules: { action_rules: [{ action: "web_api_test", decision: "allow" }, { action: "exploit_execution", decision: "require_approval" }, { action: "service_disruption", decision: "deny" }, { action: "sensitive_data_read", decision: "allow" }, { action: "privilege_escalation", decision: "allow" }, { action: "code_execution", decision: "deny" }] } };
assert.deepEqual(stepActions({ id: "a", technique_id: "xss", phase: "Initial Access" }).sort(), ["exploit_execution", "web_api_test"]);
assert.ok(stepActions({ id: "a", technique_id: "race-condition", impact: "disrupt" }).includes("service_disruption"));
assert.equal(stepVerdict({ id: "a", technique_id: "xss" }, roe).decision, "require_approval");
assert.equal(stepVerdict({ id: "a", technique_id: "os-command-injection" }, roe).decision, "deny");
assert.equal(stepVerdict({ id: "a", technique_id: "object-authorization-bypass", phase: "Privilege Escalation" }, roe).decision, "allow");
assert.deepEqual(checkRoe([{ id: "a", technique_id: "os-command-injection" }, { id: "b", technique_id: "xss" }], roe).map((p) => p.code), ["roe-deny", "roe-approval"]);
assert.deepEqual(checkRoe([{ id: "a", technique_id: "xss" }], undefined).map((p) => p.code), ["roe-missing"]);
assert.equal(pickRoe([{ ...roe, status: "draft", id: 9, version: 9 }, roe, { ...roe, id: 1, version: 1 }], "shop")?.version, 2);
assert.equal(pickRoe([roe], "other"), undefined);
assert.equal(pickRoe([{ ...roe, valid_until: "2020-01-01T00:00" }], "shop"), undefined);

// Templates pass the builder's own checks, so an operator starts from something that can run.
const everything = new Set(TEMPLATES.flatMap((template) => template.steps.map((item) => item.technique)));
for (const template of TEMPLATES) {
  const { steps, skipped } = templateSteps(template, everything, (id) => id);
  assert.equal(skipped, 0, template.id);
  const errors = validateFlow(steps.map((step) => ({ ...step, role: roleOf(step.tags) }))).filter((problem) => problem.level === "error");
  assert.deepEqual(errors, [], template.id);
  assert.deepEqual(validateFlow(steps.map((step) => ({ ...step, role: roleOf(step.tags) }))).filter((problem) => problem.code === "regress"), [], `${template.id} order`);
}
assert.equal(templateSteps(TEMPLATES[0], new Set(["csrf"]), (id) => id).skipped, 3);
// A move that cannot be made says what would mend it: a layer that can follow, or a place where the step fits.
const broken = [step("a", "Initial Access", "web"), step("b", "Execution", "service"), step("c", "Execution", "web", { technique_id: "weak-account-recovery" })];
const jump = validateFlow(broken.map((item) => ({ ...item }))).find((problem) => problem.code === "jump");
assert.ok(jump && jump.stepId === "c");
assert.deepEqual(jump.fixes.filter((fix) => fix.kind === "role").map((fix) => fix.role), ["service", "api", "database"]);
assert.deepEqual(jump.fixes.find((fix) => fix.kind === "move"), { kind: "move", to: 1 });
// CVSS 3.1 base scores, as the specification gives them.
assert.equal(cvssScore("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H"), 9.8);
assert.equal(cvssScore("CVSS:3.1/AV:N/AC:L/PR:N/UI:R/S:C/C:L/I:L/A:N"), 6.1);
assert.equal(cvssScore("CVSS:3.1/AV:N/AC:L/PR:L/UI:N/S:U/C:H/I:L/A:N"), 7.1);
assert.equal(cvssScore("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:N/I:N/A:N"), 0);
assert.equal(cvssScore("nonsense"), null);
assert.equal(bandOf(9.8), "critical"); assert.equal(bandOf(6.1), "medium"); assert.equal(bandOf(7), "high"); assert.equal(bandOf(3.9), "low");
// A step that changes or disturbs the target has to say how it is undone.
assert.ok(codes([step("a", "Initial Access", "web", { impact: "write" })]).includes("no-cleanup"));
assert.ok(!codes([step("a", "Initial Access", "web", { impact: "write", cleanup: "계정 삭제" })]).includes("no-cleanup"));
assert.ok(!codes([step("a", "Initial Access", "web", { impact: "read" })]).includes("no-cleanup"));
console.log("flowModel tests passed");
