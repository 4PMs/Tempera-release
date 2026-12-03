import type { StepRow, Verdict } from "../analysis/analysisModel.ts";
import type { StagedRows } from "../analysis/types.ts";
import { stepNo } from "../../utils/stepNo.ts";

/** What the Run's model log (GET /api/runs/{id}/model-log) says: the reply behind each step and, when the counts allow, the call's tokens. */
export type ModelTurn = {
  step: number | null;
  action_id: string | null;
  raw: string;
  messages: { role?: string; content?: unknown }[] | null;
  call: { model: string | null; provider: string | null; prompt_tokens: number | null; completion_tokens: number | null; latency_ms: number | null; finish_reason: string | null } | null;
};
export type ModelLog = { instruction: string | null; prompt_id: string | null; prompts_recorded: boolean; calls_paired: boolean; turns: ModelTurn[] };

/**
 * What a node of the trace is, in Langfuse's words: the Run is the TRACE, a stage of work a SPAN-like group, the agent's decision a
 * GENERATION (the model call), and what it then did a TOOL call (the request, the gateway's judgement, the response).
 */
export type TraceType = "TRACE" | "STAGE" | "GENERATION" | "TOOL";

export type TraceNode = {
  id: string;
  type: TraceType;
  name: string;
  /** The step this node belongs to, for GENERATION and TOOL. */
  seq?: number;
  /** Milliseconds on the clock, or null when the step carried no time. */
  startMs: number | null;
  durationMs: number | null;
  tokens: { prompt: number | null; completion: number | null } | null;
  /** Policy verdict of the step, for TOOL nodes (and the step's GENERATION). */
  verdict?: Verdict;
  row?: StepRow;
  turn?: ModelTurn;
  children: TraceNode[];
};

export const ROOT_ID = "trace";

const ms = (value: string | number | undefined): number | null => {
  const parsed = typeof value === "number" ? value : value ? Date.parse(value) : NaN;
  return Number.isFinite(parsed) ? parsed : null;
};
const callName = (row: StepRow) => (row.kind === "browser" ? [row.op, row.target].filter(Boolean).join(" ") : row.kind === "command" ? row.command ?? "command" : row.kind === "done" ? row.finish ?? "done" : [row.method, row.path].filter(Boolean).join(" ")) || "—";

const span = (nodes: TraceNode[]) => {
  const starts = nodes.map((node) => node.startMs).filter((value): value is number => value != null);
  const ends = nodes.filter((node) => node.startMs != null && node.durationMs != null).map((node) => (node.startMs as number) + (node.durationMs as number));
  if (starts.length === 0) return { startMs: null, durationMs: null };
  const start = Math.min(...starts);
  return { startMs: start, durationMs: ends.length ? Math.max(...ends) - start : null };
};

/**
 * The Run as a trace: the Run at the root, its stages under it, and under each stage, step by step, the agent's decision (the model call
 * that produced the step, with its tokens when the model log can place them) and the tool call it made. A stage with no name is not drawn:
 * a Run with one unnamed stage lists its steps straight under the Run. The decision of a step starts before the step does, by the time the
 * call took, which is when the model was thinking.
 */
export function buildTrace(title: string, stages: StagedRows[], log: ModelLog | undefined, runDurationSec: number | null | undefined, totalTokens: { prompt: number | null; completion: number | null } | null): TraceNode {
  const turnOf = new Map((log?.turns ?? []).filter((turn) => turn.action_id).map((turn) => [turn.action_id as string, turn]));
  const stepNodes = (rows: StepRow[]): TraceNode[] => rows.flatMap((row): TraceNode[] => {
    const turn = turnOf.get(row.action.action_id);
    const at = ms(row.time);
    const latency = turn?.call?.latency_ms ?? null;
    const nodes: TraceNode[] = [];
    if (turn || row.thought) {
      nodes.push({
        id: `gen:${row.seq}`, type: "GENERATION", name: row.thought ? row.thought.split("\n")[0] : `#${stepNo(row.seq)}`, seq: row.seq,
        startMs: at != null && latency != null ? at - latency : at, durationMs: latency, verdict: row.verdict, row, turn,
        tokens: turn?.call && (turn.call.prompt_tokens != null || turn.call.completion_tokens != null) ? { prompt: turn.call.prompt_tokens, completion: turn.call.completion_tokens } : null, children: [],
      });
    }
    if (row.kind !== "done") nodes.push({ id: `tool:${row.seq}`, type: "TOOL", name: `#${stepNo(row.seq)} ${callName(row)}`, seq: row.seq, startMs: at, durationMs: row.tookMs, verdict: row.verdict, row, tokens: null, children: [] });
    return nodes;
  });

  const named = stages.length > 1 || stages.some((stage) => stage.name);
  const children: TraceNode[] = named
    ? stages.filter((stage) => stage.rows.length > 0).map((stage) => {
      const steps = stepNodes(stage.rows);
      return { id: `stage:${stage.id}`, type: "STAGE" as const, name: stage.name ?? "—", ...span(steps), tokens: null, children: steps };
    })
    : stepNodes(stages.flatMap((stage) => stage.rows));
  const covered = span(children);
  return {
    id: ROOT_ID, type: "TRACE", name: title, startMs: covered.startMs,
    durationMs: runDurationSec != null && runDurationSec > 0 ? runDurationSec * 1000 : covered.durationMs, tokens: totalTokens, children,
  };
}

export type TraceRow = { node: TraceNode; depth: number; /** For each ancestor level, whether a connector runs down past this row. */ treeLines: boolean[]; isLast: boolean; hasChildren: boolean };

/** The nodes in the order the tree shows them, a collapsed node's children left out, with what the connectors need. */
export function flattenTrace(root: TraceNode, collapsed: ReadonlySet<string>): TraceRow[] {
  const rows: TraceRow[] = [];
  const walk = (node: TraceNode, depth: number, treeLines: boolean[], isLast: boolean) => {
    rows.push({ node, depth, treeLines, isLast, hasChildren: node.children.length > 0 });
    if (collapsed.has(node.id)) return;
    node.children.forEach((child, index) => walk(child, depth + 1, [...treeLines, !isLast], index === node.children.length - 1));
  };
  walk(root, 0, [], true);
  return rows;
}

/** A row that is most of the Run reads in the foreground, as Langfuse does: at or above this share of the Run's own total. */
export const EMPHASIS_SHARE = 0.75;
export const isEmphasized = (value: number | null | undefined, total: number | null | undefined) => value != null && total != null && total > 0 && value / total >= EMPHASIS_SHARE;

export const nodeById = (root: TraceNode, id: string): TraceNode | undefined => {
  if (root.id === id) return root;
  for (const child of root.children) { const found = nodeById(child, id); if (found) return found; }
  return undefined;
};

/** Which node a step opens: its tool call, else its decision. */
export const nodeIdOfStep = (root: TraceNode, seq: number): string | undefined => (nodeById(root, `tool:${seq}`) ?? nodeById(root, `gen:${seq}`))?.id;
