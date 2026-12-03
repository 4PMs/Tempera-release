import assert from "node:assert/strict";
import { EMPHASIS_SHARE, buildTrace, flattenTrace, isEmphasized, nodeIdOfStep } from "./traceModel.ts";

const row = (seq, extra = {}) => ({ seq, kind: "http", method: "GET", path: `/p${seq}`, verdict: "allowed", thought: `think ${seq}`, time: 1000 * seq, tookMs: 1000, action: { action_id: `action-${seq}` }, ...extra });
const stage = (id, name, rows) => ({ id, name, rows });

// Named stages become STAGE nodes; under each, a step is its decision then its tool call.
const trace = buildTrace("Run", [stage("a", "RECON", [row(1), row(2)]), stage("b", "EXPLOIT", [row(3, { verdict: "goal" })])], undefined, 10, null);
assert.deepEqual(trace.children.map((node) => [node.type, node.name, node.children.map((child) => child.id)]), [["STAGE", "RECON", ["gen:1", "tool:1", "gen:2", "tool:2"]], ["STAGE", "EXPLOIT", ["gen:3", "tool:3"]]]);
assert.equal(trace.durationMs, 10000, "the Run's own duration wins");
assert.equal(trace.children[0].startMs, 1000);
assert.equal(trace.children[0].durationMs, 2000, "a stage spans its first start to its last end");

// One unnamed stage is not drawn.
const flat = buildTrace("Run", [stage("x", null, [row(1)])], undefined, null, null);
assert.deepEqual(flat.children.map((node) => node.id), ["gen:1", "tool:1"]);
assert.equal(flat.durationMs, 1000, "without a Run duration the steps' span stands in");

// The model log places a call on its step by action id; its latency puts the decision before the step.
const log = { instruction: "go", prompt_id: null, prompts_recorded: false, calls_paired: true, turns: [{ step: 1, action_id: "action-1", raw: "{}", messages: null, call: { model: "m", provider: "p", prompt_tokens: 10, completion_tokens: 3, latency_ms: 400, finish_reason: "stop" } }] };
const withLog = buildTrace("Run", [stage("x", null, [row(1), row(2, { thought: undefined })])], log, null, null);
const generation = withLog.children[0];
assert.deepEqual([generation.startMs, generation.durationMs, generation.tokens], [600, 400, { prompt: 10, completion: 3 }]);
assert.deepEqual(withLog.children.map((node) => node.id), ["gen:1", "tool:1", "tool:2"], "a step with neither a reply nor a thought has no decision");

// A step with no time has no position; a done step is a decision only.
const untimed = buildTrace("Run", [stage("x", null, [row(1, { time: undefined }), { seq: 2, kind: "done", finish: "stop", verdict: "allowed", action: { action_id: "action-2" }, thought: "done" }])], undefined, null, null);
assert.equal(untimed.children[1].startMs, null);
assert.deepEqual(untimed.children.map((node) => node.id), ["gen:1", "tool:1", "gen:2"]);

// Flatten: tree order, connectors, and a collapsed node hides its children.
const rows = flattenTrace(trace, new Set());
assert.deepEqual(rows.map((item) => item.node.id), ["trace", "stage:a", "gen:1", "tool:1", "gen:2", "tool:2", "stage:b", "gen:3", "tool:3"]);
assert.deepEqual(rows.find((item) => item.node.id === "tool:2").treeLines, [false, true], "the last stage's spine ends, the Run's does not");
assert.equal(rows.find((item) => item.node.id === "stage:b").isLast, true);
assert.deepEqual(flattenTrace(trace, new Set(["stage:a"])).map((item) => item.node.id), ["trace", "stage:a", "stage:b", "gen:3", "tool:3"]);

// Emphasis and step lookup.
assert.equal(isEmphasized(75, 100), true);
assert.equal(isEmphasized(74, 100), false);
assert.equal(isEmphasized(1, 0), false);
assert.equal(EMPHASIS_SHARE, 0.75);
assert.equal(nodeIdOfStep(trace, 3), "tool:3");
assert.equal(nodeIdOfStep(withLog, 99), undefined);

console.log("run trace model tests passed");
