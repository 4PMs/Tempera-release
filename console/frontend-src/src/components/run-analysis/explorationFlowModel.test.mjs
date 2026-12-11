import assert from "node:assert/strict";
import { buildExplorationFlow } from "./explorationFlowModel.ts";

const http = (seq, path, verdict = "allowed") => ({
  seq,
  kind: "http",
  method: "GET",
  path,
  verdict,
  status_code: 200,
  response_body_snippet: seq === 2 ? "admin response" : "ok",
});

const rows = [http(1, "/login"), http(2, "/login", "goal"), http(3, "/admin")];
const flow = buildExplorationFlow(rows, {
  state: "confirmed",
  mapped: true,
  score: { value: 9.8 },
  weaknesses: [{ id: "CWE-89", name: "SQL injection", state: "confirmed", step: 2, score: { value: 9.8 } }],
});

assert.deepEqual(flow.nodes.map((node) => node.kind), ["goal", "intent", "fact", "intent", "fact", "intent", "fact", "finding", "end"]);
assert.deepEqual(flow.edges.slice(0, 5).map((edge) => edge.relation), ["spawns", "yields", "derived_from", "yields", "derived_from"]);
assert.equal(flow.nodeOfStep.get(2), "intent:2");
assert.equal(flow.edges.find((edge) => edge.kind === "finding")?.relation, "proves");
assert.equal(flow.nodes.at(-1).end, "goal");

console.log("exploration flow model tests passed");

