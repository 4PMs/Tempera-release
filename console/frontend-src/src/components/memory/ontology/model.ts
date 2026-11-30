/**
 * What the graph page draws, whichever endpoint it came from: the entity/relation ontology of an environment's memory, or the similarity
 * between its indexed Runs. Both become entities with a type and relations with a name, so one canvas, one search and one panel serve both.
 */
import type { MemoryGraph, MemoryOntologyGraph } from "../../../api/client.ts";

export type OntoNode = {
  id: string;
  label: string;
  type: string;
  description: string;
  props: Record<string, string | number | boolean | null>;
  enabled: boolean;
  /** how many indexed chunks back this entity */
  evidence: number;
  /** Run ids the entity was extracted from */
  sources: string[];
};

export type OntoEdge = {
  id: string;
  source: string;
  target: string;
  relation: string;
  description: string;
  weight: number;
  enabled: boolean;
  evidence: number;
};

export type OntoModel = { nodes: OntoNode[]; edges: OntoEdge[] };
export type Adjacency = { out: Map<string, OntoEdge[]>; into: Map<string, OntoEdge[]> };

export const fromOntology = (graph: MemoryOntologyGraph): OntoModel => ({
  nodes: graph.nodes.map((node) => ({
    id: node.id,
    label: node.entity_name,
    type: node.entity_type,
    description: node.description ?? "",
    props: node.properties ?? {},
    enabled: node.enabled !== false,
    evidence: node.evidence_count,
    sources: node.source_ids ?? [],
  })),
  edges: graph.edges.map((edge) => ({
    id: edge.id,
    source: edge.source,
    target: edge.target,
    relation: edge.relation,
    description: edge.description ?? "",
    weight: edge.weight || 1,
    enabled: edge.enabled !== false,
    evidence: edge.evidence_count,
  })),
});

export const fromSimilarity = (graph: MemoryGraph): OntoModel => ({
  nodes: graph.nodes.map((node) => ({
    id: node.run_id,
    label: node.scenario ?? node.run_id,
    type: "Run",
    description: "",
    props: { run_id: node.run_id, findings: node.finding_count, cwe: node.cwe_ids.join(", ") || null, indexed_at: node.indexed_at },
    enabled: true,
    evidence: node.finding_count,
    sources: [node.run_id],
  })),
  edges: graph.edges.map((edge) => ({
    id: `${edge.source}|similar|${edge.target}`,
    source: edge.source,
    target: edge.target,
    relation: "similar",
    description: edge.shared_cwes.length ? `공통 CWE ${edge.shared_cwes.join(", ")}` : "",
    weight: edge.similarity,
    enabled: true,
    evidence: edge.shared_cwes.length,
  })),
});

/**
 * The same similarity graph with the Runs of one scenario folded into one entity. A scenario is run many times and those Runs are all alike,
 * so drawn one by one they pile into a single ball; folded, a node is a scenario, its size says how many Runs it holds, and a relation
 * between two scenarios carries the strongest similarity between any of their Runs.
 */
export const fromSimilarityByScenario = (graph: MemoryGraph): OntoModel => {
  const key = (node: MemoryGraph["nodes"][number]) => node.scenario ?? node.run_id;
  const groupOf = new Map(graph.nodes.map((node) => [node.run_id, key(node)]));
  const groups = new Map<string, MemoryGraph["nodes"]>();
  for (const node of graph.nodes) groups.set(key(node), [...(groups.get(key(node)) ?? []), node]);
  const nodes: OntoNode[] = [...groups.entries()].map(([scenario, runs]) => ({
    id: `scenario:${scenario}`,
    label: scenario,
    type: "Scenario",
    description: "",
    props: { runs: runs.length, findings: runs.reduce((sum, run) => sum + run.finding_count, 0), cwe: [...new Set(runs.flatMap((run) => run.cwe_ids))].join(", ") || null },
    enabled: true,
    evidence: runs.length,
    sources: runs.map((run) => run.run_id),
  }));
  const strongest = new Map<string, OntoEdge>();
  for (const edge of graph.edges) {
    const from = groupOf.get(edge.source);
    const to = groupOf.get(edge.target);
    if (from === undefined || to === undefined || from === to) continue;
    const [source, target] = from < to ? [from, to] : [to, from];
    const id = `scenario:${source}|similar|scenario:${target}`;
    const kept = strongest.get(id);
    if (kept) { kept.evidence += 1; if (edge.similarity > kept.weight) kept.weight = edge.similarity; continue; }
    strongest.set(id, { id, source: `scenario:${source}`, target: `scenario:${target}`, relation: "similar", description: "", weight: edge.similarity, enabled: true, evidence: 1 });
  }
  return { nodes, edges: [...strongest.values()] };
};

export function adjacencyOf(model: OntoModel): Adjacency {
  const out = new Map<string, OntoEdge[]>();
  const into = new Map<string, OntoEdge[]>();
  for (const edge of model.edges) {
    out.set(edge.source, [...(out.get(edge.source) ?? []), edge]);
    into.set(edge.target, [...(into.get(edge.target) ?? []), edge]);
  }
  return { out, into };
}

export const degreeOf = (adjacency: Adjacency, id: string) => (adjacency.out.get(id)?.length ?? 0) + (adjacency.into.get(id)?.length ?? 0);

export function neighborIds(adjacency: Adjacency, id: string): string[] {
  const ids = new Set<string>();
  for (const edge of adjacency.out.get(id) ?? []) ids.add(edge.target);
  for (const edge of adjacency.into.get(id) ?? []) ids.add(edge.source);
  return [...ids];
}

/** Entity types in the order they are listed, drawn and ringed: the ones the schema names first, any other after. */
export function typesOf(model: OntoModel, order: string[] = []): string[] {
  const present = new Set(model.nodes.map((node) => node.type));
  const known = order.filter((type) => present.has(type));
  return [...known, ...[...present].filter((type) => !known.includes(type)).sort()];
}

export const countByType = (model: OntoModel): Map<string, number> => {
  const counts = new Map<string, number>();
  for (const node of model.nodes) counts.set(node.type, (counts.get(node.type) ?? 0) + 1);
  return counts;
};
