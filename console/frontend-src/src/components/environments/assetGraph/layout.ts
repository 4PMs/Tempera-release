/**
 * Where the nodes go. Two layouts, both deterministic (the same graph always lands in the same place, so a reload does not shuffle what the
 * reader had learned):
 *
 * - `force`: a spring layout (Fruchterman-Reingold) started from rings by kind. Related nodes sit close, unrelated ones apart, so clusters read
 *   at a glance (BloodHound's default).
 * - `layers`: columns by kind from left to right (environment, host, weakness, classification), each column ordered by the average position of
 *   what it connects to so edges cross as little as they can.
 */
import type { GraphModel, NodeKind } from "./model.ts";

export type LayoutKind = "force" | "layers";
export type Point = { x: number; y: number };

const RING: Record<NodeKind, number> = { environment: 0, host: 0.9, weakness: 1.7, owasp: 2.6, technique: 2.9, scenario: 3.2 };
const COLUMN: Record<NodeKind, number> = { host: 0, environment: 1, weakness: 2, owasp: 3, technique: 4, scenario: 5 };

/** A fixed pseudo-random sequence, so layouts do not change between loads. */
const seeded = (seed: number) => () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 2 ** 32; };

function ringStart(model: GraphModel): Map<string, Point> {
  const random = seeded(7);
  const out = new Map<string, Point>();
  const byKind = new Map<NodeKind, string[]>();
  for (const node of model.nodes) byKind.set(node.kind, [...(byKind.get(node.kind) ?? []), node.id]);
  for (const [kind, ids] of byKind) {
    ids.forEach((id, index) => {
      const angle = (index / Math.max(ids.length, 1)) * Math.PI * 2 + random() * 0.2;
      const radius = kind === "environment" && ids.length === 1 ? 0 : (RING[kind] || 1) + (kind === "environment" ? 0.8 : 0);
      out.set(id, { x: Math.cos(angle) * radius, y: Math.sin(angle) * radius });
    });
  }
  return out;
}

/** The groups of nodes that are connected to each other, biggest first. */
export function componentsOf(model: GraphModel): string[][] {
  const parent = new Map(model.nodes.map((node) => [node.id, node.id]));
  const find = (id: string): string => { let root = id; while (parent.get(root) !== root) root = parent.get(root) as string; parent.set(id, root); return root; };
  for (const edge of model.edges) { const a = find(edge.source); const b = find(edge.target); if (a !== b) parent.set(a, b); }
  const groups = new Map<string, string[]>();
  for (const node of model.nodes) groups.set(find(node.id), [...(groups.get(find(node.id)) ?? []), node.id]);
  return [...groups.values()].sort((a, b) => b.length - a.length || a[0].localeCompare(b[0]));
}

function forceOne(model: GraphModel, start: Map<string, Point>): Map<string, Point> {
  const ids = model.nodes.map((node) => node.id);
  const n = ids.length;
  if (n < 2) return new Map(ids.map((id) => [id, { x: 0, y: 0 }]));
  const index = new Map(ids.map((id, i) => [id, i]));
  const x = ids.map((id) => (start.get(id) as Point).x);
  const y = ids.map((id) => (start.get(id) as Point).y);
  const links = model.edges.map((edge) => [index.get(edge.source), index.get(edge.target)] as [number | undefined, number | undefined]).filter((pair): pair is [number, number] => pair[0] != null && pair[1] != null);
  const area = Math.max(n, 6) * 1.2;
  const k = Math.sqrt(area / n);
  const iterations = n > 400 ? 80 : n > 200 ? 150 : 260;
  let temperature = Math.sqrt(area) / 4;
  const cool = temperature / (iterations + 1);
  for (let step = 0; step < iterations; step += 1) {
    const dx = new Array<number>(n).fill(0);
    const dy = new Array<number>(n).fill(0);
    for (let i = 0; i < n; i += 1) {
      for (let j = i + 1; j < n; j += 1) {
        let ex = x[i] - x[j];
        let ey = y[i] - y[j];
        let dist = Math.hypot(ex, ey);
        if (dist < 0.01) { ex = (i - j) * 0.01; ey = 0.01; dist = Math.hypot(ex, ey); }
        const push = (k * k) / dist;
        dx[i] += (ex / dist) * push; dy[i] += (ey / dist) * push;
        dx[j] -= (ex / dist) * push; dy[j] -= (ey / dist) * push;
      }
    }
    for (const [a, b] of links) {
      const ex = x[a] - x[b];
      const ey = y[a] - y[b];
      const dist = Math.max(Math.hypot(ex, ey), 0.01);
      const pull = (dist * dist) / k;
      dx[a] -= (ex / dist) * pull; dy[a] -= (ey / dist) * pull;
      dx[b] += (ex / dist) * pull; dy[b] += (ey / dist) * pull;
    }
    for (let i = 0; i < n; i += 1) {
      dx[i] -= x[i] * 0.04; dy[i] -= y[i] * 0.04;
      const length = Math.max(Math.hypot(dx[i], dy[i]), 0.0001);
      const move = Math.min(length, temperature);
      x[i] += (dx[i] / length) * move; y[i] += (dy[i] / length) * move;
    }
    temperature -= cool;
  }
  return new Map(ids.map((id, i) => [id, { x: x[i], y: y[i] }]));
}

/**
 * Each group of connected nodes is laid out on its own, then the groups are set side by side with the biggest in the middle. Laid out together,
 * a node with no relations would be pushed to the far edge and the fit would shrink everything to make room for it.
 */
export function layoutForce(model: GraphModel): Map<string, Point> {
  const start = ringStart(model);
  const groups = componentsOf(model);
  const placed = groups.map((ids) => {
    const member = new Set(ids);
    const part: GraphModel = { nodes: model.nodes.filter((node) => member.has(node.id)), edges: model.edges.filter((edge) => member.has(edge.source) && member.has(edge.target)) };
    const local = forceOne(part, start);
    const xs = [...local.values()].map((point) => point.x);
    const ys = [...local.values()].map((point) => point.y);
    const box = { minX: Math.min(...xs), maxX: Math.max(...xs), minY: Math.min(...ys), maxY: Math.max(...ys) };
    return { local, box };
  });
  const out = new Map<string, Point>();
  const gap = 2.4;
  // largest at the origin, the rest alternately to its right and left, each clear of the one before
  let right = 0;
  let left = 0;
  placed.forEach(({ local, box }, i) => {
    const width = box.maxX - box.minX;
    const midX = (box.minX + box.maxX) / 2;
    const midY = (box.minY + box.maxY) / 2;
    let centre = 0;
    if (i > 0) {
      if (i % 2 === 1) { centre = right + gap + width / 2; right = centre + width / 2; }
      else { centre = left - gap - width / 2; left = centre - width / 2; }
    } else { right = width / 2; left = -width / 2; }
    for (const [id, point] of local) out.set(id, { x: point.x - midX + centre, y: point.y - midY });
  });
  return out;
}

export function layoutLayers(model: GraphModel): Map<string, Point> {
  const columns = new Map<number, string[]>();
  for (const node of model.nodes) columns.set(COLUMN[node.kind], [...(columns.get(COLUMN[node.kind]) ?? []), node.id]);
  const around = new Map<string, string[]>();
  for (const edge of model.edges) {
    around.set(edge.source, [...(around.get(edge.source) ?? []), edge.target]);
    around.set(edge.target, [...(around.get(edge.target) ?? []), edge.source]);
  }
  const order = [...columns.keys()].sort((a, b) => a - b);
  const pos = new Map<string, Point>();
  const place = (list: string[], col: number) => {
    const height = list.length;
    list.forEach((id, row) => pos.set(id, { x: col * 3.2, y: (row - (height - 1) / 2) * 1.1 }));
  };
  // the weakness column is the spine: its order follows the environments, then the rest follow the weaknesses
  for (const col of order) {
    const list = columns.get(col) as string[];
    if (col <= COLUMN.weakness) { place(list.sort(), col); continue; }
    const mean = (id: string) => {
      const ys = (around.get(id) ?? []).map((other) => pos.get(other)?.y).filter((value): value is number => value != null);
      return ys.length ? ys.reduce((sum, value) => sum + value, 0) / ys.length : 0;
    };
    place(list.sort((a, b) => mean(a) - mean(b) || a.localeCompare(b)), col);
  }
  return pos;
}

export const layoutOf = (model: GraphModel, kind: LayoutKind) => (kind === "layers" ? layoutLayers(model) : layoutForce(model));
