import assert from "node:assert/strict";
import { adjacencyOf, countByType, degreeOf, fromOntology, fromSimilarity, neighborIds, typesOf } from "./model.ts";
import { layoutOf } from "./layout.ts";

const node = (id, type, extra = {}) => ({ id, entity_name: id, entity_type: type, description: "", properties: {}, source_ids: ["run-1"], evidence_ids: [1], evidence_count: 1, enabled: true, degree: 0, ...extra });
const edge = (source, target, relation, extra = {}) => ({ id: `${source}|${relation}|${target}`, source, target, relation, description: "", keywords: [], weight: 1, source_ids: [], evidence_ids: [], evidence_count: 1, enabled: true, ...extra });
const graph = {
  environment: "shop",
  schema: { name: "x", version: 1, entity_types: ["Finding", "Scenario", "CWE"], relation_types: [], provenance: "" },
  nodes: [node("finding:1", "Finding"), node("finding:2", "Finding", { enabled: false }), node("cwe:89", "CWE"), node("scenario:a", "Scenario"), node("lonely", "CWE")],
  edges: [edge("finding:1", "cwe:89", "classified_as"), edge("finding:2", "cwe:89", "classified_as", { enabled: false }), edge("finding:1", "scenario:a", "in_scenario")],
  stats: { node_count: 5, edge_count: 3, finding_count: 2 },
};

const model = fromOntology(graph);
assert.equal(model.nodes.length, 5);
assert.equal(model.nodes.find((n) => n.id === "finding:2").enabled, false);
assert.equal(model.edges.find((e) => e.source === "finding:2").enabled, false);

const adjacency = adjacencyOf(model);
assert.equal(degreeOf(adjacency, "cwe:89"), 2);
assert.equal(degreeOf(adjacency, "lonely"), 0);
assert.deepEqual(neighborIds(adjacency, "finding:1").sort(), ["cwe:89", "scenario:a"]);
assert.deepEqual(typesOf(model, graph.schema.entity_types), ["Finding", "Scenario", "CWE"], "the schema order leads");
assert.deepEqual(typesOf(model, []), ["CWE", "Finding", "Scenario"], "without an order, alphabetical");
assert.equal(countByType(model).get("CWE"), 2);

for (const kind of ["atlas", "concentric", "circle"]) {
  const first = layoutOf(model, kind, graph.schema.entity_types);
  const second = layoutOf(model, kind, graph.schema.entity_types);
  assert.equal(first.size, 5, `${kind} places every entity`);
  for (const n of model.nodes) {
    const a = first.get(n.id);
    assert.ok(Number.isFinite(a.x) && Number.isFinite(a.y), `${kind} ${n.id} is finite`);
    assert.deepEqual(a, second.get(n.id), `${kind} is deterministic`);
  }
  const pts = [...first.values()];
  for (let i = 0; i < pts.length; i += 1) for (let j = i + 1; j < pts.length; j += 1) assert.ok(Math.hypot(pts[i].x - pts[j].x, pts[i].y - pts[j].y) > 0.01, `${kind}: no two entities on top of each other`);
}
const similar = fromSimilarity({ nodes: [{ run_id: "r1", scenario: "JS-001", finding_count: 2, cwe_ids: ["CWE-89"], indexed_at: "2026-01-01" }, { run_id: "r2", scenario: null, finding_count: 1, cwe_ids: [], indexed_at: "2026-01-02" }], edges: [{ source: "r1", target: "r2", similarity: 0.6, shared_cwes: ["CWE-89"] }] });
assert.equal(similar.nodes[1].label, "r2", "a run without a scenario is named by its id");
assert.equal(similar.edges[0].weight, 0.6);
assert.equal(similar.nodes[0].type, "Run");

assert.deepEqual(fromOntology({ ...graph, nodes: [], edges: [] }), { nodes: [], edges: [] });
console.log("ontology model ok");
