import dagre from "@dagrejs/dagre";

/**
 * Left-to-right (or top-down) layered layout for a node graph, by dagre (MIT). Pure geometry, no React, so it is
 * tested without a browser. dagre breaks cycles itself, so a Run that returns to an earlier asset still lays out.
 */

export type LayoutNode = { id: string; w: number; h: number };
export type LayoutEdge = { source: string; target: string };
export type Placed = { x: number; y: number; w: number; h: number };
export type DagLayout = { nodes: Map<string, Placed>; bounds: Placed };

type Options = { direction?: "LR" | "TB"; nodeGap?: number; rankGap?: number };

export function layoutDag(nodes: LayoutNode[], edges: LayoutEdge[], { direction = "LR", nodeGap = 36, rankGap = 84 }: Options = {}): DagLayout {
  const graph = new dagre.graphlib.Graph();
  graph.setGraph({ rankdir: direction, nodesep: nodeGap, ranksep: rankGap, marginx: 0, marginy: 0 });
  graph.setDefaultEdgeLabel(() => ({}));
  for (const node of nodes) graph.setNode(node.id, { width: node.w, height: node.h });
  const known = new Set(nodes.map((node) => node.id));
  // One layout edge per pair: parallel and return moves are separate drawn edges, but they do not need extra ranks.
  const seen = new Set<string>();
  for (const edge of edges) {
    const key = `${edge.source}\u0000${edge.target}`;
    if (edge.source === edge.target || seen.has(key) || !known.has(edge.source) || !known.has(edge.target)) continue;
    seen.add(key);
    graph.setEdge(edge.source, edge.target);
  }
  dagre.layout(graph);

  // dagre reports centers; React Flow places by the top-left corner.
  const placed = new Map<string, Placed>();
  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
  for (const node of nodes) {
    const at = graph.node(node.id);
    const box = { x: at.x - node.w / 2, y: at.y - node.h / 2, w: node.w, h: node.h };
    placed.set(node.id, box);
    minX = Math.min(minX, box.x);
    minY = Math.min(minY, box.y);
    maxX = Math.max(maxX, box.x + box.w);
    maxY = Math.max(maxY, box.y + box.h);
  }
  const bounds = placed.size ? { x: minX, y: minY, w: maxX - minX, h: maxY - minY } : { x: 0, y: 0, w: 1, h: 1 };
  return { nodes: placed, bounds };
}
