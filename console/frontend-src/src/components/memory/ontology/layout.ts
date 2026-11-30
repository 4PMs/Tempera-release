/**
 * Where the entities go. Three layouts, each the same for the same graph:
 *
 * - `atlas`: ForceAtlas2, the layout LightRAG's viewer starts from. Connected entities pull together, hubs push their neighbours out.
 * - `concentric`: Cytoscape's concentric layout. One ring per entity type, the busiest entities nearest the middle.
 * - `circle`: every entity on one circle, grouped by type.
 */
import Graph from "graphology";
import forceAtlas2 from "graphology-layout-forceatlas2";
import { degreeOf, adjacencyOf, typesOf, type OntoModel } from "./model.ts";

export type LayoutKind = "atlas" | "concentric" | "circle";
export type Point = { x: number; y: number };

const seeded = (seed: number) => () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 2 ** 32; };

function layoutCircle(model: OntoModel, order: string[]): Map<string, Point> {
  const rank = new Map(typesOf(model, order).map((type, index) => [type, index]));
  const sorted = [...model.nodes].sort((a, b) => (rank.get(a.type) ?? 0) - (rank.get(b.type) ?? 0) || a.label.localeCompare(b.label));
  const radius = Math.max(3, sorted.length / 6);
  return new Map(sorted.map((node, index) => {
    const angle = (index / sorted.length) * Math.PI * 2;
    return [node.id, { x: Math.cos(angle) * radius, y: Math.sin(angle) * radius }];
  }));
}

function layoutConcentric(model: OntoModel, order: string[]): Map<string, Point> {
  const adjacency = adjacencyOf(model);
  const out = new Map<string, Point>();
  // the type with the fewest entities in the middle, the most on the outer ring, where there is room for their names
  const rings = typesOf(model, order).map((type) => ({ type, members: model.nodes.filter((node) => node.type === type) })).sort((a, b) => a.members.length - b.members.length);
  let previous = 0;
  rings.forEach(({ members }, ring) => {
    members.sort((a, b) => degreeOf(adjacency, b.id) - degreeOf(adjacency, a.id) || a.label.localeCompare(b.label));
    const fitsAll = (members.length * 1.3) / (2 * Math.PI);
    const radius = ring === 0 && members.length === 1 ? 0 : Math.max(previous + 2, fitsAll);
    previous = radius;
    members.forEach((node, index) => {
      const angle = (index / members.length) * Math.PI * 2 + ring * 0.5;
      out.set(node.id, { x: Math.cos(angle) * radius, y: Math.sin(angle) * radius });
    });
  });
  return out;
}

function layoutAtlas(model: OntoModel, order: string[]): Map<string, Point> {
  const start = layoutConcentric(model, order);
  const random = seeded(11);
  const graph = new Graph({ type: "undirected", multi: false });
  for (const node of model.nodes) {
    const at = start.get(node.id) ?? { x: 0, y: 0 };
    graph.addNode(node.id, { x: at.x + (random() - 0.5) * 0.3, y: at.y + (random() - 0.5) * 0.3 });
  }
  for (const edge of model.edges) {
    if (edge.source !== edge.target && !graph.hasEdge(edge.source, edge.target)) graph.addEdge(edge.source, edge.target, { weight: edge.weight });
  }
  if (graph.order > 1) {
    forceAtlas2.assign(graph, { iterations: graph.order > 600 ? 120 : 300, settings: { gravity: 1, scalingRatio: 40, strongGravityMode: true, slowDown: 2, barnesHutOptimize: graph.order > 300 } });
  }
  return new Map(graph.nodes().map((id) => [id, { x: graph.getNodeAttribute(id, "x") as number, y: graph.getNodeAttribute(id, "y") as number }]));
}

export function layoutOf(model: OntoModel, kind: LayoutKind, typeOrder: string[] = []): Map<string, Point> {
  const raw = kind === "circle" ? layoutCircle(model, typeOrder) : kind === "concentric" ? layoutConcentric(model, typeOrder) : layoutAtlas(model, typeOrder);
  // centred on the origin, so changing layout does not move the view's centre
  const points = [...raw.values()];
  if (points.length === 0) return raw;
  const cx = (Math.min(...points.map((p) => p.x)) + Math.max(...points.map((p) => p.x))) / 2;
  const cy = (Math.min(...points.map((p) => p.y)) + Math.max(...points.map((p) => p.y))) / 2;
  return new Map([...raw].map(([id, p]) => [id, { x: p.x - cx, y: p.y - cy }]));
}
