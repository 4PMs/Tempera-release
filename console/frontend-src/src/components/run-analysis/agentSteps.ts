import type { SpanPolicy, TraceSpan, TraceSpanAttribute, TraceSpanCategory, TraceSpanStatus } from "@/components/agent-prism/types";
import type { Verdict } from "../analysis/analysisModel.ts";
import type { TraceNode } from "./traceModel.ts";
import { stepNo } from "../../utils/format";

/** What each node of the Run's trace is, in AgentPrism's words: the Run is the agent, a stage a chain, the model's decision an LLM call, what it then did a tool execution. */
const CATEGORY: Record<TraceNode["type"], TraceSpanCategory> = { TRACE: "agent_invocation", STAGE: "chain_operation", GENERATION: "llm_call", TOOL: "tool_execution" };

/** A broken rule is an error, a block a warning (the defence worked), anything else went through. */
const STATUS: Record<Verdict, TraceSpanStatus> = { violation: "error", blocked: "warning", goal: "success", allowed: "success" };

const text = (key: string, value: string | number | null | undefined): TraceSpanAttribute[] => (value == null || value === "" ? [] : [{ key, value: typeof value === "number" ? { intValue: value } : { stringValue: value } }]);
const asText = (value: unknown) => (value == null ? "" : typeof value === "string" ? value : JSON.stringify(value, null, 2));

export type AgentStepsLabels = { result: string; verdict: (verdict: Verdict) => string; gateway: string; reason: string; status: string; technique: string; rules: string; declared: string; seq: string; model: string; finish: string;
  summary?: (text: string) => string;
  /** The words for a code (`reason`, `decision`) or a stage name (`stage`); a value it does not know is left as it is. */
  say?: (kind: "reason" | "decision" | "stage", value: string) => string };

/**
 * The Run's trace as AgentPrism spans. Times come from the steps; a node with none starts where its parent does and takes no time. A step's
 * attributes carry what the gateway and the rules of engagement said about it, which is what AgentPrism's Attributes tab lists.
 */
export function agentSteps(root: TraceNode, labels: AgentStepsLabels, fallbackStart: number, instruction: string | null): { spans: TraceSpan[]; seqOf: Map<string, number> } {
  const seqOf = new Map<string, number>();
  const build = (node: TraceNode, parentStart: number): TraceSpan => {
    const start = node.startMs ?? parentStart;
    const say = (kind: "reason" | "decision" | "stage", value: string | null | undefined): string => (value == null ? "" : labels.say ? labels.say(kind, value) : value);
    const end = node.durationMs != null ? start + node.durationMs : start;
    const row = node.row;
    const call = node.turn?.call;
    if (node.seq != null) seqOf.set(node.id, node.seq);
    const attributes: TraceSpanAttribute[] = [
      ...text(labels.seq, node.seq != null ? `#${stepNo(node.seq)}` : null),
      ...(node.verdict ? text(labels.result, labels.verdict(node.verdict)) : []),
      ...(node.type === "TOOL" && row ? [
        ...text(labels.gateway, say("decision", row.decision)),
        ...text(labels.reason, say("reason", row.reason)),
        ...text(labels.status, row.status ?? null),
        ...text(labels.technique, row.technique ? `${row.technique.id}${row.technique.name ? ` ${row.technique.name}` : ""}` : null),
        ...text(labels.rules, row.categories.join(", ")),
        ...(row.mismatch && row.declared ? text(labels.declared, [row.declared.method, row.declared.path].filter(Boolean).join(" ")) : []),
      ] : []),
      ...(node.verdict === "violation" && row ? text("error.message", [labels.verdict(node.verdict), say("reason", row.reason) || row.categories.join(", ")].filter(Boolean).join(": ")) : []),
      ...(node.type === "GENERATION" ? [...text(labels.model, call?.model), ...text(labels.finish, call?.finish_reason)] : []),
    ];
    const tokens = node.tokens;
    const children = node.children.map((child) => build(child, start));
    const input = node.type === "TOOL" ? row?.request ?? "" : node.type === "GENERATION" ? (node.turn?.messages ?? []).map((message) => `${message.role ?? "message"}: ${asText(message.content)}`).join("\n\n") : node.type === "TRACE" ? instruction ?? "" : "";
    const output = node.type === "TOOL" ? row?.response ?? "" : node.type === "GENERATION" ? node.turn?.raw ?? row?.thought ?? "" : "";
    const joined = (method?: string, path?: string) => [method, path].filter(Boolean).join(" ");
    const policy: SpanPolicy | undefined = node.type === "TOOL" && row && node.verdict ? {
      verdict: node.verdict, categories: row.categories, mismatch: row.mismatch,
      ...(row.decision ? { decision: say("decision", row.decision) } : {}), ...(row.reason ? { reason: say("reason", row.reason) } : {}),
      ...(row.kind === "http" && joined(row.declared?.method, row.declared?.path) ? { declared: joined(row.declared?.method, row.declared?.path) } : {}),
      ...(row.kind === "http" ? { observed: joined(row.method, row.path) } : {}),
      ...(row.technique ? { technique: `${row.technique.id}${row.technique.name ? ` ${row.technique.name}` : ""}` } : {}),
    } : undefined;
    return {
      id: node.id,
      title: node.type === "STAGE" ? say("stage", node.name) : node.type === "GENERATION" ? labels.summary?.(node.name) ?? node.name : node.name,
      type: CATEGORY[node.type],
      status: node.verdict && node.type !== "TRACE" ? STATUS[node.verdict] : "success",
      startTime: new Date(start),
      endTime: new Date(end),
      ...(input ? { input } : {}),
      ...(output ? { output } : {}),
      attributes,
      ...(policy ? { metadata: { policy } } : {}),
      raw: row ? [JSON.stringify(row.action, null, 2)] : [],
      ...(tokens && (tokens.prompt != null || tokens.completion != null) ? { tokenUsage: { input: { tokens: tokens.prompt ?? 0 }, output: { tokens: tokens.completion ?? 0 } } } : {}),
      ...(children.length ? { children } : {}),
    };
  };
  const start = root.startMs ?? fallbackStart;
  return { spans: [build(root, start)], seqOf };
}
