import assert from "node:assert/strict";
import test from "node:test";
import { groupStages, stepCall, stepProgress, toAgentSteps, toSteps } from "./stageModel.ts";

const step = (seq, phase = null, roe = "allowed") => ({ seq, phase, roe, kind: "http" });

test("steps group by the Run's stages, the newest one is running", () => {
  const steps = [step(0), step(1), step(2), step(3)];
  const stages = groupStages(steps, [{ name: "탐색", start_seq: 0, end_seq: 1 }, { name: "침투", start_seq: 2, end_seq: 5 }, { name: "정리", start_seq: 9, end_seq: 12 }], true);
  assert.deepEqual(stages.map((stage) => [stage.name, stage.steps.length, stage.state]), [["탐색", 2, "done"], ["침투", 2, "running"], ["정리", 0, "pending"]]);
});

test("without stages the steps group by phase, then by nothing", () => {
  assert.deepEqual(groupStages([step(0, "recon"), step(1, "recon"), step(2, "exploit")], [], true).map((stage) => [stage.name, stage.steps.length]), [["recon", 2], ["exploit", 1]]);
  assert.equal(groupStages([step(0), step(1)], [], false).length, 1);
});

test("an ended Run has every stage done, violations are counted per stage", () => {
  const stages = groupStages([step(0), step(1, null, "violation")], [{ name: "A", start_seq: 0, end_seq: 5 }], false);
  assert.equal(stages[0].state, "done");
  assert.equal(stages[0].violations, 1);
});

test("progress is the step share of the budget", () => {
  assert.equal(stepProgress(12, 30), 40);
  assert.equal(stepProgress(40, 30), 100);
  assert.equal(stepProgress(3, null), null);
});

test("only actions that did or said something become steps", () => {
  assert.deepEqual(toSteps([{ seq: 1, action_id: "a", thought: "x" }, { seq: 0, action_id: "b" }, { seq: 2, action_id: "c", method: "GET", path: "/" }]).map((item) => item.seq), [1, 2]);
});

test("requests the page made on its own are not steps of the agent", () => {
  const steps = toAgentSteps([
    { seq: 0, action_id: "a", raw_action: { action: "browser", op: "goto", target: "/" } },
    { seq: 1, action_id: "b", method: "GET", path: "/main.js", status_code: 200 },
    { seq: 2, action_id: "c", method: "GET", path: "/socket.io/", raw_action: {} },
    { seq: 3, action_id: "d", thought: "look around", method: "GET", path: "/rest/products" },
  ]);
  assert.deepEqual(steps.map((item) => item.seq), [0, 3]);
});

test("the raw action says what kind of thing a step was", () => {
  const steps = toSteps([
    { seq: 0, action_id: "a", raw_action: { action: "browser", op: "goto", target: "/#/" }, thought: "open" },
    { seq: 1, action_id: "b", raw_action: { action: "run_tool", argv: ["python3", "-c", "print(1)"] } },
    { seq: 2, action_id: "c", raw_action: { action: "command" }, method: "TCP", path: "tcp://10.0.0.1:21-8080" },
    { seq: 3, action_id: "d", raw_action: { action: "done", reason: "finished" } },
    { seq: 4, action_id: "e", raw_action: { action: "http_request" }, method: "GET", path: "/" },
  ]);
  assert.deepEqual(steps.map((item) => item.kind), ["browser", "command", "command", "done", "http"]);
  assert.deepEqual(steps.map(stepCall), ["goto /#/", "python3 -c print(1)", "TCP tcp://10.0.0.1:21-8080", "finished", "GET /"]);
});

test("spans that all cover the whole Run are capabilities, not phases, and are not drawn as stages", () => {
  // spans that all cover the whole Run are capabilities, not phases: the steps are not repeated under each
  const overlapping = groupStages(
    [{ seq: 0, kind: "http" }, { seq: 1, kind: "http" }],
    [{ name: "a", start_seq: 0, end_seq: 5 }, { name: "b", start_seq: 0, end_seq: 5 }],
    false,
  );
  assert.deepEqual(overlapping.map((stage) => [stage.name, stage.steps.length]), [[null, 2]], "overlapping spans are ignored");
  const sequentialSpans = groupStages([{ seq: 0, kind: "http" }, { seq: 3, kind: "http" }], [{ name: "later", start_seq: 2, end_seq: 5 }, { name: "first", start_seq: 0, end_seq: 1 }], false);
  assert.deepEqual(sequentialSpans.map((stage) => [stage.name, stage.steps.length]), [["first", 1], ["later", 1]], "sequential spans are stages, in order");
});
