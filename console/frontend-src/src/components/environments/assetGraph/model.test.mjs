import assert from "node:assert/strict";
import { setLang } from "../../../i18n/index.ts";
import { adjacencyOf, buildModel, countByKind, hostnameOf, neighborIds, shortestPath } from "./model.ts";
import { componentsOf, layoutForce, layoutLayers } from "./layout.ts";

const finding = (id, extra = {}) => ({ id, name: `${id} name`, owasp: { id: "A03:2021", name: "Injection" }, scenarios: ["JS-001"], attack: ["T1190"], score: { value: 9.8, band: "critical" }, status: "open", before: { reached: 3, evaluated: 5 }, ...extra });
const data = [
  { env: { name: "shop", base_url: "http://10.0.0.5:3000", excluded_hosts: ["http://10.0.0.9"], run_count: 4 }, findings: [finding("CWE-89"), finding("CWE-79", { score: { value: 6.1, band: "medium" }, owasp: { id: "A03:2021", name: "Injection" }, attack: ["T1059"] })], techniques: [{ id: "T1190", name: "Exploit Public-Facing Application" }] },
  { env: { name: "bank", base_url: "http://bank.local" }, findings: [finding("CWE-89", { score: { value: 5, band: "medium" }, status: "awaiting_retest" })], techniques: [] },
  { env: { name: "empty" }, findings: [], techniques: [] },
];

// A scenario's possible CWE that no Run here ever evaluated must not appear as a found weakness.
const unmeasured = [{ env: { name: "untested" }, findings: [finding("CWE-287", { status: "unmeasured", before: { reached: 0, evaluated: 0 } })], techniques: [] }];
const unmeasuredModel = buildModel(unmeasured);
assert.equal(unmeasuredModel.nodes.find((node) => node.id === "weakness:CWE-287"), undefined, "an unmeasured CWE is not drawn as a weakness node");
assert.deepEqual(unmeasuredModel.nodes.map((node) => node.id), ["environment:untested"]);

assert.equal(hostnameOf("http://10.0.0.5:3000/x"), "10.0.0.5");
assert.equal(hostnameOf("bank.local:8080"), "bank.local");

const model = buildModel(data);
const ids = model.nodes.map((node) => node.id);
assert.equal(new Set(ids).size, ids.length, "node ids are unique");
for (const edge of model.edges) assert.ok(ids.includes(edge.source) && ids.includes(edge.target), `dangling edge ${edge.id}`);
assert.equal(new Set(model.edges.map((edge) => edge.id)).size, model.edges.length, "edge ids are unique");

// Shared nodes are one node, joined to both environments.
assert.equal(model.nodes.filter((node) => node.id === "weakness:CWE-89").length, 1);
const sql = model.nodes.find((node) => node.id === "weakness:CWE-89");
assert.equal(sql.band, "critical", "the weakness keeps the worst band of its environments");
assert.equal(sql.score, 9.8);
const weakEdges = model.edges.filter((edge) => edge.relation === "weak_to" && edge.target === "weakness:CWE-89");
assert.deepEqual(weakEdges.map((edge) => edge.source).sort(), ["environment:bank", "environment:shop"]);
assert.equal(weakEdges.find((edge) => edge.source === "environment:bank").props.status, "awaiting_retest", "what differs by environment lives on the edge");

// Counts and details.
const counts = countByKind(model);
assert.equal(counts.environment, 3);
assert.equal(counts.weakness, 2);
assert.equal(counts.owasp, 1);
assert.equal(counts.technique, 2);
const detail = (id) => model.nodes.find((node) => node.id === id).detail;
// Korean console: the technique, the OWASP category and the weakness read in Korean; English console: the catalogue's own names.
assert.equal(detail("technique:T1190"), "공개된 애플리케이션 악용");
assert.equal(detail("owasp:A03:2021"), "인젝션");
assert.equal(detail("weakness:CWE-89"), "입력이 SQL 질의에 섞이는 SQL 인젝션");
setLang("en");
const english = buildModel(data);
assert.equal(english.nodes.find((node) => node.id === "technique:T1190").detail, "Exploit Public-Facing Application");
assert.equal(english.nodes.find((node) => node.id === "owasp:A03:2021").detail, "Injection");
setLang("ko");
assert.equal(model.nodes.find((node) => node.id === "host:10.0.0.9").props["범위"], "제외");

// Neighbours and paths follow edges in either direction.
const adjacency = adjacencyOf(model);
assert.ok(neighborIds(adjacency, "weakness:CWE-89").includes("environment:shop"));
assert.ok(neighborIds(adjacency, "weakness:CWE-89").includes("technique:T1190"));
const path = shortestPath(model, "environment:shop", "environment:bank");
assert.deepEqual(path.nodes, ["environment:shop", "weakness:CWE-89", "environment:bank"], "two environments are joined through the weakness they share");
assert.equal(path.edges.length, 2);
assert.equal(shortestPath(model, "environment:shop", "environment:empty"), null, "an unconnected environment has no path");
assert.deepEqual(shortestPath(model, "environment:shop", "environment:shop"), { nodes: ["environment:shop"], edges: [] });
assert.equal(shortestPath(model, "environment:shop", "nope"), null);

// Layouts: every node placed, finite, and the same twice.
for (const layout of [layoutForce, layoutLayers]) {
  const first = layout(model);
  const second = layout(model);
  assert.equal(first.size, model.nodes.length, `${layout.name} places every node`);
  for (const node of model.nodes) {
    const a = first.get(node.id);
    const b = second.get(node.id);
    assert.ok(Number.isFinite(a.x) && Number.isFinite(a.y), `${layout.name} ${node.id} is finite`);
    assert.deepEqual(a, b, `${layout.name} is deterministic`);
  }
}
// Layers: weaknesses sit right of environments, classifications right of weaknesses.
const layers = layoutLayers(model);
assert.ok(layers.get("weakness:CWE-89").x > layers.get("environment:shop").x);
assert.ok(layers.get("owasp:A03:2021").x > layers.get("weakness:CWE-89").x);
// Force: no two nodes on top of each other.
const spread = layoutForce(model);
const pts = [...spread.values()];
for (let i = 0; i < pts.length; i += 1) for (let j = i + 1; j < pts.length; j += 1) assert.ok(Math.hypot(pts[i].x - pts[j].x, pts[i].y - pts[j].y) > 0.05, "nodes do not overlap");

// Disconnected groups are laid out apart and side by side, the largest first, so an environment with no relations does not stretch the view.
const groups = componentsOf(model);
assert.equal(groups.length, 2, "the connected environments are one group, the empty one is another");
assert.ok(groups[0].length > groups[1].length);
const boxOf = (ids) => { const p = ids.map((id) => spread.get(id)); return { minX: Math.min(...p.map((q) => q.x)), maxX: Math.max(...p.map((q) => q.x)), minY: Math.min(...p.map((q) => q.y)), maxY: Math.max(...p.map((q) => q.y)) }; };
const big = boxOf(groups[0]);
const small = boxOf(groups[1]);
assert.ok(small.minX > big.maxX || small.maxX < big.minX, "groups sit side by side, not on top of each other");
const gapBetween = Math.max(small.minX - big.maxX, big.minX - small.maxX);
assert.ok(gapBetween < 6, `the isolated group stays near the main one (gap ${gapBetween.toFixed(2)})`);

assert.deepEqual(buildModel([]), { nodes: [], edges: [] });
console.log("assetGraph model ok");
