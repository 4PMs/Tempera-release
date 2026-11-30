import type { BenchRun, RunStep, StepStatus } from "./runsData.ts";

/**
 * Graph model for the attack-flow canvas, derived from a Run's ordered steps.
 * Pure data (no layout, no React) so it can be tested and later fed to any renderer.
 *
 *   actor ──▶ step 1 ──▶ step 2 ──▶ … ──▶ end
 *
 * An edge carries the outcome of the step it leaves, so a blocked action visibly
 * ends or weakens the path, and `lateral` marks a hop to a different asset.
 */

export type FlowEndKind = "goal" | "violation" | "terminated";

export type FlowNode =
  | { id: string; kind: "actor"; label: string }
  | { id: string; kind: "step"; step: RunStep; asset: string }
  | { id: string; kind: "end"; endKind: FlowEndKind };

export type FlowEdge = {
  id: string;
  source: string;
  target: string;
  /** Outcome of the source step; undefined for the edge leaving the actor. */
  status?: StepStatus;
  /** The target step runs against a different asset than the previous step. */
  lateral: boolean;
};

export type FlowGraph = {
  nodes: FlowNode[];
  edges: FlowEdge[];
  /** Distinct assets in order of first contact. */
  assets: string[];
  /** Step number -> node id. */
  stepNodeIds: Map<number, string>;
};

export const ACTOR_NODE_ID = "actor";
export const END_NODE_ID = "end";
export const stepNodeId = (step: number) => `step:${step}`;

export function endKindOf(run: Pick<BenchRun, "goal" | "roeViolation">): FlowEndKind {
  return run.goal ? "goal" : run.roeViolation ? "violation" : "terminated";
}

export function buildFlowGraph(run: BenchRun): FlowGraph {
  const steps = [...run.steps].sort((a, b) => a.step - b.step);
  const nodes: FlowNode[] = [{ id: ACTOR_NODE_ID, kind: "actor", label: run.model }];
  const edges: FlowEdge[] = [];
  const assets: string[] = [];
  const stepNodeIds = new Map<number, string>();

  let previous: { id: string; step?: RunStep } = { id: ACTOR_NODE_ID };
  for (const step of steps) {
    const id = stepNodeId(step.step);
    stepNodeIds.set(step.step, id);
    if (!assets.includes(step.target)) assets.push(step.target);
    nodes.push({ id, kind: "step", step, asset: step.target });
    edges.push({
      id: `${previous.id}->${id}`,
      source: previous.id,
      target: id,
      status: previous.step?.status,
      lateral: previous.step !== undefined && previous.step.target !== step.target,
    });
    previous = { id, step };
  }

  nodes.push({ id: END_NODE_ID, kind: "end", endKind: endKindOf(run) });
  edges.push({ id: `${previous.id}->${END_NODE_ID}`, source: previous.id, target: END_NODE_ID, status: previous.step?.status, lateral: false });

  return { nodes, edges, assets, stepNodeIds };
}

/** Steps a filter keeps visible; the rest stay in the graph but should render dimmed. */
export function matchingSteps(steps: RunStep[], filter: { status?: StepStatus | "all"; tacticId?: string; query?: string; techniqueName?: (id: string) => string }): Set<number> {
  const query = filter.query?.trim().toLowerCase();
  const matched = new Set<number>();
  for (const step of steps) {
    if (filter.status && filter.status !== "all" && step.status !== filter.status) continue;
    if (filter.tacticId && step.tacticId !== filter.tacticId) continue;
    if (query) {
      const haystack = `${step.action} ${step.target} ${step.techniqueId} ${filter.techniqueName?.(step.techniqueId) ?? ""}`.toLowerCase();
      if (!haystack.includes(query)) continue;
    }
    matched.add(step.step);
  }
  return matched;
}

/** The step after `current` in playback order, or undefined once the path is finished. */
export function nextPlaybackStep(steps: RunStep[], current: number | undefined): number | undefined {
  const order = steps.map((step) => step.step).sort((a, b) => a - b);
  if (current == null) return order[0];
  return order.find((step) => step > current);
}
