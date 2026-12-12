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

const persisted = buildExplorationFlow(
  [http(1, "/login")],
  undefined,
  "Run exploration",
  {
    knowledge_graph: {
      nodes: [
        { id: "asset:1", kind: "asset", asset_kind: "endpoint", key: "https://example.test" },
        { id: "intent:intent-a", kind: "attack_step" },
        { id: "intent:intent-b", kind: "attack_step" },
        { id: "evidence:abc", kind: "evidence" },
        { id: "evidence:def", kind: "evidence", status_code: 404, summary: "login page not found" },
      ],
      edges: [
        { source: "asset:1", relation: "scopes", target: "intent:intent-a" },
        { source: "intent:intent-a", relation: "precedes", target: "intent:intent-b" },
        { source: "intent:intent-b", relation: "produces", target: "evidence:abc" },
        { source: "intent:intent-b", relation: "produces", target: "evidence:def" },
      ],
    },
    attack_chain: [{ intent_id: "intent-a", text: "Enumerate login surface" }, { intent_id: "intent-b", text: "Test authenticated area", depends_on: ["intent-a"] }],
    assets: [{ id: "1", asset_key: "https://example.test", kind: "endpoint" }],
    facts: [],
    findings: [{ id: 7, cwe_id: "CWE-89", name: "SQL injection", source_intent_id: "intent-b", status: "confirmed" }],
    intents: [{ id: "intent-a", text: "Enumerate login surface", state: "done" }, { id: "intent-b", text: "Test authenticated area", state: "done" }],
  },
);

assert.ok(persisted.nodes.some((node) => node.kind === "asset"));
assert.ok(persisted.nodes.some((node) => node.kind === "evidence"));
// An evidence node with a recorded status/summary shows it instead of the bare hash a reader cannot act on.
assert.equal(persisted.nodes.find((node) => node.id === "evidence:def")?.summary, "HTTP 404 · login page not found");
assert.equal(persisted.nodes.find((node) => node.id === "evidence:abc")?.summary, "abc");
assert.equal(persisted.nodes.filter((node) => node.kind === "intent" && node.label === "Asset asset:1").length, 0);
assert.ok(persisted.nodes.some((node) => node.kind === "intent" && node.label === "Enumerate login surface"));
assert.ok(persisted.nodes.some((node) => node.kind === "finding" && node.cwe === "CWE-89"));
assert.ok(persisted.edges.some((edge) => edge.relation === "scopes"));
assert.ok(persisted.edges.some((edge) => edge.relation === "produces"));
assert.ok(persisted.edges.some((edge) => edge.relation === "derived_from"));

console.log("persisted exploration graph tests passed");

