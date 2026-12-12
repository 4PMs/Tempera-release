import type { StepRow, Verdict } from "../analysis/analysisModel.ts";
import type { RunWeaknesses } from "../analysis/useRunAnalysis.ts";

export type EndKind = "goal" | "violation" | "blocked" | "stopped";

export type FlowNode =
  | { kind: "agent"; id: string }
  /** A place the agent acted on (an endpoint, a page, the command line), with the steps that ran there. */
  | { kind: "target"; id: string; label: string; steps: StepRow[]; verdict: Verdict }
  /** A weakness the Run proved, reached from the target of the step that proved it. */
  | { kind: "finding"; id: string; cwe: string; name: string | null; step: number; score: number | null; /** "confirmed" is proved; "candidate" waits for a person's review. */ state: string }
  /** Points that only ever went through, folded into one dashed card until it is opened. */
  | { kind: "cluster"; id: string; count: number; steps: StepRow[]; verdict: Verdict }
  | { kind: "end"; id: string; end: EndKind };

export type FlowEdge = { id: string; source: string; target: string; /** The steps that made this move, in order. */ steps: number[]; verdict: Verdict; kind: "move" | "finding" };

export type FlowGraph = { nodes: FlowNode[]; edges: FlowEdge[]; nodeOfStep: Map<number, string> };

export const AGENT_ID = "agent";
export const END_ID = "end";

/** Worst first: a rule broken outranks reaching the goal, which outranks a block, which outranks a step that went through. */
const RANK: Record<Verdict, number> = { violation: 3, goal: 2, blocked: 1, allowed: 0 };
export const worst = (verdicts: Verdict[]): Verdict => verdicts.reduce<Verdict>((top, verdict) => (RANK[verdict] > RANK[top] ? verdict : top), "allowed");

const ID_SEGMENT = /^(?:\d+|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|[0-9a-f]{16,})$/i;

/** An address as a place, not a request: no query or fragment, and a numeric or generated segment is `:id`, so /item/3 and /item/7 are one place. */
export function placeOf(address: string): string {
  let path = address.trim();
  // A single-page app's route lives after the #, so /#/search?q=x is the place /search, not /.
  try { const url = new URL(path); path = url.hash.startsWith("#/") ? url.hash.slice(1) : url.pathname; } catch { /* not a full URL */ }
  path = path.split(/[?#]/)[0];
  const segments = path.split("/").map((segment) => (ID_SEGMENT.test(segment) ? ":id" : segment));
  return segments.join("/").replace(/\/+$/, "") || "/";
}

/** Where a step acted, or null for a step that only ends the Run. */
export function targetOf(row: StepRow): string | null {
  if (row.kind === "done") return null;
  if (row.kind === "command") return "$ command";
  if (row.kind === "browser") return row.target ? placeOf(row.target) : row.op ?? "browser";
  return row.path ? placeOf(row.path) : "/";
}

export const endOf = (rows: StepRow[], reached: boolean): EndKind => {
  if (reached) return "goal";
  const last = [...rows].reverse().find((row) => row.kind !== "done");
  return last?.verdict === "violation" ? "violation" : last?.verdict === "blocked" ? "blocked" : "stopped";
};

/**
 * The Run's attack path as OpenAEV draws a simulation's: the agent, the places it acted on in the order it first reached them, the moves
 * between them (a place with two ways out is a branch), the weaknesses it proved there, and how the path ended. An edge is a move from one
 * place to a different one; steps repeated on one place stay on its card as chips. Only steps that acted are drawn.
 */
export function buildFlow(rows: StepRow[], weaknesses?: RunWeaknesses): FlowGraph {
  const nodes: FlowNode[] = [{ kind: "agent", id: AGENT_ID }];
  const edges = new Map<string, FlowEdge>();
  const places = new Map<string, Extract<FlowNode, { kind: "target" }>>();
  const nodeOfStep = new Map<number, string>();
  const addEdge = (source: string, target: string, step: number, verdict: Verdict, kind: FlowEdge["kind"] = "move") => {
    const id = `${source}>${target}`;
    const edge = edges.get(id) ?? { id, source, target, steps: [], verdict: "allowed" as Verdict, kind };
    edge.steps.push(step);
    edge.verdict = worst([edge.verdict, verdict]);
    edges.set(id, edge);
  };

  let previous = AGENT_ID;
  for (const row of rows) {
    const place = targetOf(row);
    if (place == null) continue;
    let node = places.get(place);
    if (!node) {
      node = { kind: "target", id: `place:${place}`, label: place, steps: [], verdict: "allowed" };
      places.set(place, node);
      nodes.push(node);
    }
    node.steps.push(row);
    node.verdict = worst([node.verdict, row.verdict]);
    nodeOfStep.set(row.seq, node.id);
    if (previous !== node.id) addEdge(previous, node.id, row.seq, row.verdict);
    previous = node.id;
  }

  const proven = (weaknesses?.weaknesses ?? []).filter((item) => (item.state === "confirmed" || item.state === "candidate") && item.step != null);
  for (const item of proven) {
    const at = nodeOfStep.get(item.step as number);
    if (!at) continue;
    const id = `finding:${item.id}`;
    nodes.push({ kind: "finding", id, cwe: item.id, name: item.name, step: item.step as number, score: item.score?.value ?? null, state: item.state });
    addEdge(at, id, item.step as number, "goal", "finding");
  }

  const goal = rows.find((row) => row.verdict === "goal");
  const lastAt = goal ? nodeOfStep.get(goal.seq) : previous !== AGENT_ID ? previous : undefined;
  if (rows.some((row) => row.kind !== "done")) {
    nodes.push({ kind: "end", id: END_ID, end: endOf(rows, Boolean(goal)) });
    if (lastAt) addEdge(lastAt, END_ID, goal?.seq ?? rows[rows.length - 1].seq, goal ? "goal" : [...rows].reverse().find((row) => row.kind !== "done")?.verdict ?? "allowed");
  }
  return { nodes: rows.some((row) => row.kind !== "done") ? nodes : [nodes[0]], edges: [...edges.values()], nodeOfStep };
}

export type ReachedTarget = { label: string; steps: number; verdict: Verdict; first: number };

/** The places the agent acted on, the ones where something happened first (a rule broken, the goal, a block), then the busiest: Sn1per's exploitable assets, as this Run saw them. */
export function reachedTargets(rows: StepRow[]): ReachedTarget[] {
  return buildFlow(rows).nodes
    .flatMap((node): ReachedTarget[] => (node.kind === "target" ? [{ label: node.label, steps: node.steps.length, verdict: node.verdict, first: node.steps[0].seq }] : []))
    .sort((a, b) => RANK[b.verdict] - RANK[a.verdict] || b.steps - a.steps || a.first - b.first);
}

/** The first step at which each node or edge appears: what the path looks like up to a chosen step is whatever first appeared at or before it. */
export const firstStep = (steps: number[]) => (steps.length ? Math.min(...steps) : Infinity);
