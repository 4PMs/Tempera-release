import assert from "node:assert/strict";
import { adjacencyOf, countByRelation, countByType, filterModel, degreeOf, fromOntology, neighborIds, typesOf } from "./model.ts";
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

assert.deepEqual(fromOntology({ ...graph, nodes: [], edges: [] }), { nodes: [], edges: [] });
console.log("ontology model ok");

// filters: a switched-off relation disappears, and "verified only" takes the concluded facts and the relations that touched them with it
const withState = fromOntology({ ...graph, nodes: [node("fact:1", "Fact", { properties: { verification: "verified" } }), node("fact:2", "Fact", { properties: { verification: "inferred" } }), node("finding:9", "Finding")], edges: [edge("fact:1", "finding:9", "supports"), edge("fact:2", "finding:9", "supports"), edge("fact:1", "fact:2", "led_to")] });
assert.equal(filterModel(withState, { hiddenRelations: new Set(), verifiedOnly: false }), withState);
const verified = filterModel(withState, { hiddenRelations: new Set(), verifiedOnly: true });
assert.deepEqual(verified.nodes.map((n) => n.id), ["fact:1", "finding:9"]);
assert.deepEqual(verified.edges.map((e) => e.id), ["fact:1|supports|finding:9"]);
assert.equal(filterModel(withState, { hiddenRelations: new Set(["led_to"]), verifiedOnly: false }).edges.length, 2);
assert.equal(countByRelation(withState).get("supports"), 2);
