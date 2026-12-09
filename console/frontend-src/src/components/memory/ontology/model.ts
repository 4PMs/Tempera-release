/**
 * What the graph page draws, whichever endpoint it came from: the entity/relation ontology of an environment's memory, or the similarity
 * between its indexed Runs. Both become entities with a type and relations with a name, so one canvas, one search and one panel serve both.
 */
import type { MemoryOntologyGraph } from "../../../api/client.ts";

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

export type GraphFilter = { hiddenRelations: Set<string>; verifiedOnly: boolean };

/** The graph as the filters leave it: only the relations still switched on, and, when asked, nothing the agent merely concluded. A relation never outlives either end. */
export function filterModel(model: OntoModel, filter: GraphFilter): OntoModel {
  if (filter.hiddenRelations.size === 0 && !filter.verifiedOnly) return model;
  const nodes = filter.verifiedOnly ? model.nodes.filter((node) => node.props["verification"] !== "inferred") : model.nodes;
  const ids = new Set(nodes.map((node) => node.id));
  return { nodes, edges: model.edges.filter((edge) => !filter.hiddenRelations.has(edge.relation) && ids.has(edge.source) && ids.has(edge.target)) };
}

export const countByRelation = (model: OntoModel): Map<string, number> => {
  const counts = new Map<string, number>();
  for (const edge of model.edges) counts.set(edge.relation, (counts.get(edge.relation) ?? 0) + 1);
  return counts;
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
