import type { BenchRun, RunStep, StepStatus } from "./runsData.ts";
import { endKindOf, type FlowEndKind } from "./flowGraph.ts";

/**
 * BloodHound-style attack path: nodes are assets, edges are the moves between them.
 * Every step of the Run lives on exactly one asset node, so a long Run that keeps working
 * the same host stays one small node (with numbered chips) instead of a card per step.
 *
 *   attacker ──▶ web-01 ──▶ db-01 ──▶ goal
 */

export type AssetKind = "web" | "database" | "cloud" | "server";

export type AssetGraphNode =
  | { id: string; kind: "actor"; label: string }
  | { id: string; kind: "asset"; label: string; assetKind: AssetKind; steps: RunStep[]; status: StepStatus }
  | { id: string; kind: "end"; endKind: FlowEndKind };

export type AssetGraphEdge = {
  id: string;
  source: string;
  target: string;
  /** The step that moved the attack onto the target asset; absent on the edge into the end node. */
  via?: RunStep;
  status?: StepStatus;
};

export type AssetGraph = { nodes: AssetGraphNode[]; edges: AssetGraphEdge[]; nodeOfStep: Map<number, string> };

export const ASSET_ACTOR_ID = "actor";
export const ASSET_END_ID = "end";
export const assetNodeId = (asset: string) => `asset:${asset}`;

/** Most alarming outcome first: a node that saw a breach reads as a breach. */
const SEVERITY: StepStatus[] = ["violation", "goal", "blocked", "allowed"];

export function worstStatus(steps: RunStep[]): StepStatus {
  return SEVERITY.find((status) => steps.some((step) => step.status === status)) ?? "allowed";
}

export function assetKindOf(name: string): AssetKind {
  const n = name.toLowerCase();
  if (/(^|[-_.])(db|sql|mysql|postgres|redis|mongo|data)/.test(n)) return "database";
  if (/(cloud|s3|bucket|aws|gcp|azure|iam|k8s|kube|metadata)/.test(n)) return "cloud";
  if (/(^|[-_.])(web|app|api|http|gateway|portal|front)/.test(n)) return "web";
  return "server";
}

/** "/rest/products/search?q=1" -> "/rest"; "/" stays "/"; a name that is not a URL path (a host) is kept whole. */
export function areaOf(target: string): string {
  if (!target.startsWith("/")) return target;
  const first = target.split(/[?#]/)[0].split("/")[1];
  return first ? `/${first}` : "/";
}

/**
 * What a step's node is keyed on. Requests to one app share areas (/rest, /ftp, /api), and a node per full URL
 * would give a long thin line, so steps group by area. If the Run touches only one area the grouping would
 * fold everything into a single node, so each path stays its own node instead.
 */
export function assetKeyFn(steps: RunStep[]): (step: RunStep) => string {
  const areas = new Set(steps.map((step) => areaOf(step.target)));
  return areas.size >= 2 ? (step) => areaOf(step.target) : (step) => step.target;
}

export function buildAssetGraph(run: BenchRun): AssetGraph {
  const steps = [...run.steps].sort((a, b) => a.step - b.step);
  const nodes: AssetGraphNode[] = [{ id: ASSET_ACTOR_ID, kind: "actor", label: run.model }];
  const edges: AssetGraphEdge[] = [];
  const nodeOfStep = new Map<number, string>();
  const byAsset = new Map<string, Extract<AssetGraphNode, { kind: "asset" }>>();

  const keyOf = assetKeyFn(steps);
  let current = ASSET_ACTOR_ID;
  let last: RunStep | undefined;
  for (const step of steps) {
    const key = keyOf(step);
    const id = assetNodeId(key);
    let node = byAsset.get(key);
    if (!node) {
      node = { id, kind: "asset", label: key, assetKind: assetKindOf(key), steps: [], status: "allowed" };
      byAsset.set(key, node);
      nodes.push(node);
    }
    node.steps.push(step);
    nodeOfStep.set(step.step, id);
    // Staying on the same asset is a chip on the node; only a change of asset is a move.
    if (id !== current) {
      edges.push({ id: `${current}->${id}#${step.step}`, source: current, target: id, via: step, status: step.status });
      current = id;
    }
    last = step;
  }
  for (const node of byAsset.values()) node.status = worstStatus(node.steps);

  nodes.push({ id: ASSET_END_ID, kind: "end", endKind: endKindOf(run) });
  edges.push({ id: `${current}->${ASSET_END_ID}`, source: current, target: ASSET_END_ID, status: last?.status });
  return { nodes, edges, nodeOfStep };
}
