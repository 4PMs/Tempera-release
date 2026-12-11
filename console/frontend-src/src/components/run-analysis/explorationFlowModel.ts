import type { StepRow, Verdict } from "../analysis/analysisModel.ts";
import type { RunWeaknesses } from "../analysis/useRunAnalysis.ts";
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
  | { kind: "intent"; id: string; seq: number; step: StepRow; label: string; summary: string }
  | { kind: "fact"; id: string; seq: number; step: StepRow; label: string; summary: string }
  | { kind: "finding"; id: string; cwe: string; name: string | null; step: number; score: number | null; state: string }
  | { kind: "end"; id: string; end: ReturnType<typeof endOf> };

export type ExplorationRelation = "spawns" | "derived_from" | "yields" | "proves";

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

