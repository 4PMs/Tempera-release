import type { StepRow, Verdict } from "../analysis/analysisModel.ts";
import type { RunGraph, RunWeaknesses } from "../analysis/useRunAnalysis.ts";
import { endOf } from "./flowModel.ts";

/**
 * The full, ARTEX-shaped view of one Run.
 *
 * `flowModel` deliberately folds repeated requests into endpoint cards for the
 * compact path/network views. This model keeps every acted-on step as an
 * intent, gives it an observed fact, and preserves the lineage between them.
 */
export type ExplorationNode =
  | { kind: "goal"; id: string; label: string }
  | { kind: "intent"; id: string; seq?: number; step?: StepRow; label: string; summary: string }
  | { kind: "fact"; id: string; seq?: number; step?: StepRow; label: string; summary: string }
  | { kind: "finding"; id: string; cwe: string; name: string | null; step?: number; score: number | null; state: string }
  | { kind: "asset"; id: string; label: string; summary: string }
  | { kind: "evidence"; id: string; label: string; summary: string }
  | { kind: "end"; id: string; end: ReturnType<typeof endOf> };

export type ExplorationRelation = "spawns" | "derived_from" | "yields" | "proves" | "scopes" | "produces" | "related_to";

export type ExplorationEdge = {
  id: string;
  source: string;
  target: string;
  relation: ExplorationRelation;
  steps: number[];
  verdict: Verdict;
  kind: "lineage" | "finding";
};

export type ExplorationFlow = {
  nodes: ExplorationNode[];
  edges: ExplorationEdge[];
  nodeOfStep: Map<number, string>;
};

function stepLabel(row: StepRow): string {
  if (row.kind === "command") return `$ ${row.command || "command"}`;
  if (row.kind === "browser") return row.target || row.op || "browser";
  return `${row.method || "HTTP"} ${row.path || row.target || "/"}`;
}

function stepSummary(row: StepRow): string {
  return [row.phase, row.technique?.id, row.technique?.name].filter(Boolean).join(" / ") || stepLabel(row);
}

function legacyStepSummary(row: StepRow): string {
  return [row.phase, row.technique?.id, row.technique?.name].filter(Boolean).join(" · ") || stepLabel(row);
}

function factSummary(row: StepRow): string {
  const status = row.action?.status_code != null ? `HTTP ${row.action.status_code}` : row.verdict;
  const body = row.action?.response_body_snippet?.replace(/\s+/g, " ").trim();
  if (!body) return status;
  return `${status} / ${body.slice(0, 160)}`;
}

const recordValue = (value: unknown): Record<string, unknown> => value && typeof value === "object" ? value as Record<string, unknown> : {};
const textValue = (value: unknown): string | undefined => typeof value === "string" && value.trim() ? value.trim() : undefined;
const refValue = (value: unknown): string | undefined => typeof value === "string" || typeof value === "number" ? String(value) : undefined;
const bareIntentRef = (value: string) => value.replace(/^intent:/, "");

function rowIntentRef(row: StepRow): string | undefined {
  const raw = recordValue(row.action?.raw_action);
  const attack = recordValue(raw.attack);
  return refValue(raw.intent_id ?? raw.intentId ?? attack.intent_id ?? attack.intentId);
}

function persistedIntentRef(value: Record<string, unknown>): string | undefined {
  return refValue(value.id ?? value.intent_id ?? value.node_id);
}

function persistedIntentLabel(value: Record<string, unknown>, ref: string): string {
  return textValue(value.text) ?? textValue(value.name) ?? textValue(value.description) ?? textValue(value.url) ?? `Intent ${ref}`;
}

function persistedIntentSummary(value: Record<string, unknown>): string {
  const preconditions = recordValue(value.preconditions);
  const dependsOn = value.depends_on ?? preconditions.depends_on;
  const dependencies = Array.isArray(dependsOn) ? dependsOn.map(String).join(", ") : "";
  return [textValue(value.phase) ?? textValue(value.attack_phase), textValue(value.state), dependencies ? `depends on ${dependencies}` : ""].filter(Boolean).join(" / ") || "planned intent";
}

function persistedFactSummary(value: Record<string, unknown>): string {
  const result = recordValue(value.result);
  const observations = Array.isArray(result.observations) ? result.observations.map(recordValue) : [];
  const observed = observations.map((item) => [textValue(item.outcome), textValue(item.status), refValue(item.status_code) && `HTTP ${item.status_code}`].filter(Boolean).join(" ")).filter(Boolean);
  return observed.join(" / ") || textValue(result.reason) || "No observation recorded";
}

function persistedAssetLabel(value: Record<string, unknown>, ref: string): string {
  return textValue(value.asset_key) ?? textValue(value.key) ?? textValue(value.url) ?? textValue(value.hostname) ?? `Asset ${ref}`;
}

function augmentPersistedGraph(
  nodes: ExplorationNode[],
  edges: ExplorationEdge[],
  nodeOfStep: Map<number, string>,
  rows: StepRow[],
  graph?: RunGraph,
) {
  if (!graph) return;
  const nodeIds = new Set(nodes.map((node) => node.id));
  const intentNodeByRef = new Map<string, string>();
  const factNodeByRef = new Map<string, string>();
  const rowByIntentRef = new Map<string, StepRow>();
  const factByIntentRef = new Map<string, string>();
  const addRef = (map: Map<string, string>, ref: string, nodeId: string) => {
    map.set(ref, nodeId);
    map.set(bareIntentRef(ref), nodeId);
  };
  const addEdge = (edge: ExplorationEdge) => {
    if (!edges.some((item) => item.source === edge.source && item.target === edge.target && item.relation === edge.relation)) edges.push(edge);
  };

  for (const row of rows) {
    const ref = rowIntentRef(row);
    if (!ref) continue;
    rowByIntentRef.set(ref, row);
    rowByIntentRef.set(bareIntentRef(ref), row);
    const intentId = nodeOfStep.get(row.seq);
    if (intentId) {
      addRef(intentNodeByRef, ref, intentId);
      const factId = `fact:${row.seq}`;
      if (nodeIds.has(factId)) addRef(factNodeByRef, ref, factId);
      factByIntentRef.set(ref, factId);
    }
  }

  const intentRecords = new Map<string, Record<string, unknown>>();
  for (const value of [...graph.intents, ...graph.attack_chain]) {
    const record = recordValue(value);
    const ref = persistedIntentRef(record);
    if (ref) {
      const key = bareIntentRef(ref);
      intentRecords.set(key, { ...(intentRecords.get(key) ?? {}), ...record });
    }
  }
  for (const value of graph.knowledge_graph.nodes) {
    const record = recordValue(value);
    if (textValue(record.kind) !== "attack_step") continue;
    const ref = textValue(record.id) ? bareIntentRef(textValue(record.id)!) : undefined;
    if (ref) intentRecords.set(ref, { ...(intentRecords.get(ref) ?? {}), ...record });
  }

  for (const [ref, record] of intentRecords) {
    const row = rowByIntentRef.get(ref);
    const intentId = intentNodeByRef.get(ref) ?? `graph-intent:${ref}`;
    if (!nodeIds.has(intentId)) {
      nodes.push({ kind: "intent", id: intentId, seq: row?.seq, step: row, label: persistedIntentLabel(record, ref), summary: persistedIntentSummary(record) });
      nodeIds.add(intentId);
    }
    addRef(intentNodeByRef, ref, intentId);
    if (!factNodeByRef.has(ref)) {
      const factId = `graph-fact:${ref}`;
      nodes.push({ kind: "fact", id: factId, seq: row?.seq, step: row, label: "Observed fact", summary: persistedFactSummary(record) });
      nodeIds.add(factId);
      addRef(factNodeByRef, ref, factId);
      factByIntentRef.set(ref, factId);
      addEdge({ id: `${intentId}>${factId}`, source: intentId, target: factId, relation: "yields", steps: row ? [row.seq] : [], verdict: row?.verdict ?? "allowed", kind: "lineage" });
    }

    const preconditions = recordValue(record.preconditions);
    const dependsOn = record.depends_on ?? preconditions.depends_on;
    for (const dependency of Array.isArray(dependsOn) ? dependsOn : []) {
      const dependencyRef = refValue(dependency);
      const source = dependencyRef ? intentNodeByRef.get(bareIntentRef(dependencyRef)) : undefined;
      if (source && source !== intentId) addEdge({ id: `${source}>${intentId}:derived`, source, target: intentId, relation: "derived_from", steps: row ? [row.seq] : [], verdict: row?.verdict ?? "allowed", kind: "lineage" });
    }
  }

  const assetNodes = new Map<string, Record<string, unknown>>();
  for (const value of graph.assets) {
    const record = recordValue(value);
    const ref = refValue(record.id ?? record.asset_id ?? record.asset_key);
    if (ref) assetNodes.set(`asset:${ref}`, record);
  }
  for (const value of graph.knowledge_graph.nodes) {
    const record = recordValue(value);
    if (textValue(record.kind) === "asset" && textValue(record.id)) assetNodes.set(textValue(record.id)!, record);
  }
  for (const [id, record] of assetNodes) {
    if (nodeIds.has(id)) continue;
    const ref = id.replace(/^asset:/, "");
    nodes.push({ kind: "asset", id, label: persistedAssetLabel(record, ref), summary: textValue(record.asset_kind) ?? textValue(record.kind) ?? "asset" });
    nodeIds.add(id);
  }

  for (const value of graph.knowledge_graph.nodes) {
    const record = recordValue(value);
    if (textValue(record.kind) !== "evidence" || !textValue(record.id)) continue;
    const id = textValue(record.id)!;
    if (nodeIds.has(id)) continue;
    const statusCode = refValue(record.status_code) && `HTTP ${record.status_code}`;
    const summary = [statusCode, textValue(record.summary)].filter(Boolean).join(" · ") || id.replace(/^evidence:/, "").slice(0, 24);
    nodes.push({ kind: "evidence", id, label: "Evidence", summary });
    nodeIds.add(id);
  }

  const visualId = (value: unknown): string | undefined => {
    const raw = refValue(value);
    if (!raw) return undefined;
    if (nodeIds.has(raw)) return raw;
    if (raw.startsWith("intent:")) return intentNodeByRef.get(bareIntentRef(raw));
    return undefined;
  };
  for (const [index, value] of graph.knowledge_graph.edges.entries()) {
    const edge = recordValue(value);
    const source = visualId(edge.source);
    const target = visualId(edge.target);
    if (!source || !target || source === target) continue;
    const relation = textValue(edge.relation);
    const mappedRelation: ExplorationRelation = relation === "precedes" ? "derived_from" : relation === "produces" ? "produces" : relation === "scopes" ? "scopes" : "related_to";
    const sourceStep = nodes.find((node) => node.id === source);
    const targetStep = nodes.find((node) => node.id === target);
    const step = targetStep?.kind === "intent" ? targetStep.seq : sourceStep?.kind === "intent" ? sourceStep.seq : undefined;
    addEdge({ id: `graph-edge:${index}`, source, target, relation: mappedRelation, steps: step == null ? [] : [step], verdict: "allowed", kind: "lineage" });
  }

  const existingFindingKeys = new Set(nodes.filter((node) => node.kind === "finding").map((node) => `${node.cwe}:${node.step ?? ""}`));
  for (const [index, value] of graph.findings.entries()) {
    const record = recordValue(value);
    const ref = refValue(record.source_intent_id ?? record.intent_id);
    const row = ref ? rowByIntentRef.get(bareIntentRef(ref)) : undefined;
    const cwe = textValue(record.cwe_id) ?? textValue(record.id) ?? `finding-${index + 1}`;
    const key = `${cwe}:${row?.seq ?? ""}`;
    if (existingFindingKeys.has(key)) continue;
    const findingId = `graph-finding:${record.id ?? index}`;
    nodes.push({ kind: "finding", id: findingId, cwe, name: textValue(record.name) ?? textValue(record.summary) ?? null, step: row?.seq, score: null, state: textValue(record.status) ?? "confirmed" });
    nodeIds.add(findingId);
    existingFindingKeys.add(key);
    const source = ref ? factNodeByRef.get(bareIntentRef(ref)) ?? intentNodeByRef.get(bareIntentRef(ref)) : undefined;
    if (source) addEdge({ id: `${source}>${findingId}:proves`, source, target: findingId, relation: "proves", steps: row ? [row.seq] : [], verdict: "goal", kind: "finding" });
  }

  for (const node of nodes.filter((item): item is Extract<ExplorationNode, { kind: "intent" }> => item.kind === "intent")) {
    const hasIncoming = edges.some((edge) => edge.target === node.id && edge.relation !== "produces" && edge.relation !== "yields");
    if (!hasIncoming) addEdge({ id: `goal>${node.id}:spawns`, source: "goal", target: node.id, relation: "spawns", steps: node.seq == null ? [] : [node.seq], verdict: node.step?.verdict ?? "allowed", kind: "lineage" });
  }
}

function legacyFactSummary(row: StepRow): string {
  const status = row.action?.status_code != null ? `HTTP ${row.action.status_code}` : row.verdict;
  const body = row.action?.response_body_snippet?.replace(/\s+/g, " ").trim();
  if (!body) return status;
  return `${status} · ${body.slice(0, 160)}`;
}

/** Build a complete exploration chain without collapsing repeated places. */
export function buildExplorationFlow(
  rows: StepRow[],
  weaknesses?: RunWeaknesses,
  goalLabel = "Run exploration",
  graph?: RunGraph,
): ExplorationFlow {
  const nodes: ExplorationNode[] = [{ kind: "goal", id: "goal", label: goalLabel }];
  const edges: ExplorationEdge[] = [];
  const nodeOfStep = new Map<number, string>();
  let previous = "goal";
  let previousStep: number | undefined;
  let lastActing: string | undefined;

  for (const row of rows) {
    if (row.kind === "done") continue;

    const intentId = `intent:${row.seq}`;
    nodes.push({ kind: "intent", id: intentId, seq: row.seq, step: row, label: stepLabel(row), summary: stepSummary(row) });
    nodeOfStep.set(row.seq, intentId);
    edges.push({
      id: `${previous}>${intentId}`,
      source: previous,
      target: intentId,
      relation: previous === "goal" ? "spawns" : "derived_from",
      steps: [row.seq],
      verdict: row.verdict,
      kind: "lineage",
    });

    const factId = `fact:${row.seq}`;
    nodes.push({ kind: "fact", id: factId, seq: row.seq, step: row, label: "Observed fact", summary: factSummary(row) });
    edges.push({
      id: `${intentId}>${factId}`,
      source: intentId,
      target: factId,
      relation: "yields",
      steps: [row.seq],
      verdict: row.verdict,
      kind: "lineage",
    });

    previous = factId;
    previousStep = row.seq;
    lastActing = factId;
  }

  for (const item of weaknesses?.weaknesses ?? []) {
    if ((item.state !== "confirmed" && item.state !== "candidate") || item.step == null) continue;
    const source = nodeOfStep.get(item.step);
    if (!source) continue;
    const factId = `fact:${item.step}`;
    const sourceForFinding = nodes.some((node) => node.id === factId) ? factId : source;
    const findingId = `finding:${item.id}:${item.step}`;
    nodes.push({ kind: "finding", id: findingId, cwe: item.id, name: item.name, step: item.step, score: item.score?.value ?? null, state: item.state });
    edges.push({
      id: `${sourceForFinding}>${findingId}`,
      source: sourceForFinding,
      target: findingId,
      relation: "proves",
      steps: [item.step],
      verdict: "goal",
      kind: "finding",
    });
  }

  augmentPersistedGraph(nodes, edges, nodeOfStep, rows, graph);

  if (lastActing) {
    const reachedGoal = rows.some((row) => row.kind !== "done" && row.verdict === "goal");
    const end = endOf(rows, reachedGoal);
    const endId = "end";
    nodes.push({ kind: "end", id: endId, end });
    edges.push({
      id: `${lastActing}>${endId}`,
      source: lastActing,
      target: endId,
      relation: reachedGoal ? "proves" : "derived_from",
      steps: [previousStep ?? 0],
      verdict: reachedGoal ? "goal" : rows[rows.length - 1]?.verdict ?? "allowed",
      kind: "lineage",
    });
  }

  return { nodes, edges, nodeOfStep };
}

