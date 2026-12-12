/**
 * AttackGraph — artex exploration-graph style attack path visualization.
 * Uses @xyflow/react with artex's computeLayout (longest-path DAG + barycenter sweep).
 * Nodes are the FlowGraph targets/findings/end from flowModel, laid out left-to-right.
 */
import { useCallback, useEffect, useMemo } from "react";
import {
  ReactFlow,
  Background, BackgroundVariant,
  Controls,
  Handle, Position,
  MiniMap,
  MarkerType,
  ReactFlowProvider,
  useEdgesState,
  useNodesState,
  useReactFlow,
  useNodesInitialized,
  type Edge as RFEdge,
  type Node as RFNode,
  type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { Bot, Bug, FileCheck2, FileText, Flag, Globe, KeyRound, Route, Server, ShieldCheck, SquareTerminal, TriangleAlert, type LucideIcon } from "@/components/ui/icons";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import type { StepRow, Verdict } from "../analysis/analysisModel";
import type { RunWeaknesses } from "../analysis/useRunAnalysis";
import { buildFlow, firstStep, type FlowNode } from "./flowModel";
import { STEP_COLOR, STEP_FILL, STEP_LABEL, STEP_SOFT_FILL } from "./verdictStyle";
import { VERDICT_SHAPE } from "./AttackTimeline";
import { PLACE_COLOR, PLACE_FILL, PLACE_LABEL, placeColor, placeKindOf, type PlaceKind } from "./placeKind";

const PLACE_ICON: Record<PlaceKind, LucideIcon> = { endpoint: Server, file: FileText, auth: KeyRound, browser: Globe, command: SquareTerminal };

// ─────────────────────────────────────────────────────────────────────────────
// Layout constants — artex uses 360/140; we go slightly smaller for step cards
// ─────────────────────────────────────────────────────────────────────────────

const COL_W = 300;
const ROW_H = 110;

// ─────────────────────────────────────────────────────────────────────────────
// computeLayout — ported from artex-ko-plus exploration-graph.tsx
// Assigns columns by longest path (DFS cycle-safe), then barycenter row sweep.
// ─────────────────────────────────────────────────────────────────────────────

type LayoutEdge = { src: string; dst: string };

function pushMap(m: Map<string, string[]>, k: string, v: string) {
  const a = m.get(k);
  if (a) a.push(v);
  else m.set(k, [v]);
}

function computeLayout(nodeIds: string[], edges: LayoutEdge[]): Map<string, { x: number; y: number }> {
  const order = nodeIds;
  const idset = new Set(order);
  const valid = edges.filter((e) => idset.has(e.src) && idset.has(e.dst));
  const key = (s: string, d: string) => `${s}->${d}`;

  const out = new Map<string, string[]>();
  for (const e of valid) pushMap(out, e.src, e.dst);

  // DFS to find back-edges (break cycles)
  const seen = new Map<string, 0 | 1 | 2>();
  const back = new Set<string>();
  for (const root of order) {
    if ((seen.get(root) ?? 0) !== 0) continue;
    const stack: Array<{ u: string; i: number }> = [{ u: root, i: 0 }];
    seen.set(root, 1);
    while (stack.length) {
      const top = stack[stack.length - 1];
      const nbrs = out.get(top.u) ?? [];
      if (top.i >= nbrs.length) { seen.set(top.u, 2); stack.pop(); continue; }
      const v = nbrs[top.i++];
      const s = seen.get(v) ?? 0;
      if (s === 1) back.add(key(top.u, v));
      else if (s === 0) { seen.set(v, 1); stack.push({ u: v, i: 0 }); }
    }
  }

  // Longest-path layering (topological)
  const dagSucc = new Map<string, string[]>();
  const indeg = new Map<string, number>(order.map((id) => [id, 0]));
  for (const e of valid) {
    if (back.has(key(e.src, e.dst))) continue;
    pushMap(dagSucc, e.src, e.dst);
    indeg.set(e.dst, (indeg.get(e.dst) ?? 0) + 1);
  }
  const layer = new Map<string, number>(order.map((id) => [id, 0]));
  const queue = order.filter((id) => (indeg.get(id) ?? 0) === 0);
  for (let qi = 0; qi < queue.length; qi++) {
    const u = queue[qi];
    for (const v of dagSucc.get(u) ?? []) {
      layer.set(v, Math.max(layer.get(v) ?? 0, (layer.get(u) ?? 0) + 1));
      const d = (indeg.get(v) ?? 0) - 1;
      indeg.set(v, d);
      if (d === 0) queue.push(v);
    }
  }

  const maxLayer = Math.max(0, ...layer.values());
  const columns: string[][] = Array.from({ length: maxLayer + 1 }, () => []);
  for (const id of order) columns[layer.get(id) ?? 0].push(id);

  // Barycenter sweep to minimize edge crossings
  const colIndexOf = new Map<string, number>();
  columns.forEach((ids, c) => ids.forEach((id) => colIndexOf.set(id, c)));
  const neighbors = new Map<string, string[]>();
  for (const e of valid) {
    const cs = colIndexOf.get(e.src);
    const cd = colIndexOf.get(e.dst);
    if (cs === undefined || cd === undefined || Math.abs(cs - cd) !== 1) continue;
    pushMap(neighbors, e.src, e.dst);
    pushMap(neighbors, e.dst, e.src);
  }
  const sweep = (dir: 1 | -1) => {
    const start = dir === 1 ? 1 : columns.length - 2;
    const end = dir === 1 ? columns.length : -1;
    for (let c = start; c !== end; c += dir) {
      const ref = c - dir;
      const refIndex = new Map(columns[ref].map((id, i) => [id, i]));
      const scored = columns[c].map((id, i) => {
        const ns = (neighbors.get(id) ?? []).map((nid) => refIndex.get(nid)).filter((v): v is number => v !== undefined);
        const bary = ns.length ? ns.reduce((a, b) => a + b, 0) / ns.length : i;
        return { id, bary, i };
      });
      scored.sort((a, b) => a.bary - b.bary || a.i - b.i);
      columns[c] = scored.map((s) => s.id);
    }
  };
  for (let iter = 0; iter < 4; iter++) { sweep(1); sweep(-1); }

  const maxCount = Math.max(1, ...columns.map((c) => c.length));
  const midline = ((maxCount - 1) * ROW_H) / 2;
  const pos = new Map<string, { x: number; y: number }>();
  columns.forEach((ids, c) => {
    const startY = midline - ((ids.length - 1) * ROW_H) / 2;
    ids.forEach((id, i) => pos.set(id, { x: c * COL_W, y: startY + i * ROW_H }));
  });
  return pos;
}

// ─────────────────────────────────────────────────────────────────────────────
// Node kind metadata — maps FlowNode kinds to icons and colours
// ─────────────────────────────────────────────────────────────────────────────

type NodeKind = "goal" | "intent" | "fact" | "agent" | "target-goal" | "target-violation" | "target-blocked" | "target-allowed" | "finding" | "end-goal" | "end-violation" | "end-blocked" | "end-stopped";

type KindMeta = { label: string; Icon: LucideIcon; iconBg: string; verdict: Verdict | null };

const KIND_META: Record<NodeKind, KindMeta> = {
  "goal":            { label: "Run goal",     Icon: Flag,         iconBg: "bg-primary",            verdict: "goal" },
  "intent":          { label: "Intent",       Icon: Route,        iconBg: "bg-blue-500",           verdict: "allowed" },
  "fact":            { label: "Fact",         Icon: FileCheck2,   iconBg: "bg-amber-500",          verdict: "allowed" },
  "agent":          { label: "레드팀 에이전트", Icon: Bot,          iconBg: "bg-muted-foreground",         verdict: null },
  "target-goal":    { label: STEP_LABEL.goal,   Icon: Flag,         iconBg: "bg-primary",            verdict: "goal" },
  "target-violation": { label: STEP_LABEL.violation, Icon: TriangleAlert, iconBg: "bg-destructive-solid", verdict: "violation" },
  "target-blocked": { label: STEP_LABEL.blocked, Icon: ShieldCheck, iconBg: "bg-chart-ink",      verdict: "blocked" },
  "target-allowed": { label: "엔드포인트",       Icon: Server,      iconBg: "bg-muted-foreground",   verdict: "allowed" },
  "finding":        { label: "취약점 항목",       Icon: Bug,         iconBg: "bg-destructive-solid",  verdict: "violation" },
  "end-goal":       { label: "목표 도달",         Icon: Flag,        iconBg: "bg-primary",            verdict: "goal" },
  "end-violation":  { label: "교전 규칙 위반",    Icon: TriangleAlert, iconBg: "bg-destructive-solid", verdict: "violation" },
  "end-blocked":    { label: "차단으로 종료",     Icon: ShieldCheck, iconBg: "bg-chart-ink",      verdict: "blocked" },
  "end-stopped":    { label: "종료",              Icon: Flag,        iconBg: "bg-muted-foreground",   verdict: "allowed" },
};

const kindOf = (node: FlowNode): NodeKind => {
  if (node.kind === "agent") return "agent";
  if (node.kind === "finding") return "finding";
  if (node.kind === "end") return `end-${node.end}` as NodeKind;
  return `target-${node.verdict}` as NodeKind;
};

// ─────────────────────────────────────────────────────────────────────────────
// ReactFlow node type
// ─────────────────────────────────────────────────────────────────────────────

type AttackNodeData = {
  nodeKind: NodeKind;
  label: string;
  sublabel?: string;
  stepCount?: number;
  step?: number;
  /** What kind of place an allowed endpoint is; its icon, colour and name follow it instead of one shared grey. */
  place?: PlaceKind;
  score?: number | null;
  /** The weaknesses found on this endpoint (CWE ids); the card is marked so the place a weakness was found stands out. */
  found?: string[];
  /** A weakness the Run reported but a person has not yet accepted. */
  pending?: boolean;
  selected: boolean;
};
type AttackRFNode = RFNode<AttackNodeData, "attack">;

function AttackNode({ data }: NodeProps<AttackRFNode>) {
  const base = KIND_META[data.nodeKind];
  const place = data.nodeKind === "target-allowed" ? data.place : undefined;
  const meta = place ? { ...base, label: PLACE_LABEL[place], Icon: PLACE_ICON[place], iconBg: PLACE_FILL[place] } : base;
  const Icon = meta.Icon;
  const verdict = meta.verdict;

  return (
    <div className={cn("w-[220px] cursor-pointer select-none rounded-2xl border-2 transition-colors",
      !data.selected && data.found?.length && "border-destructive-solid/60",
      data.selected
        ? verdict === "goal" ? "border-primary" : verdict === "violation" ? "border-destructive-solid" : verdict === "blocked" ? "border-chart-ink" : "border-border"
        : "border-transparent",
    )}>
      <div className={cn("group relative rounded-lg border bg-card", data.found?.length ? "border-destructive-solid/50 bg-destructive-solid/5" : "border-border", data.pending && "border-dashed")}>
        <Handle type="target" position={Position.Left} className="!size-2 !border-2 !border-muted !bg-card opacity-0 transition-opacity group-hover:opacity-100" />
        <div className="flex items-center gap-2 px-3 pb-1.5 pt-3">
          <span className={cn("flex size-6 shrink-0 items-center justify-center rounded-lg shadow-sm", meta.iconBg)}>
            <Icon className="size-3.5 text-white" />
          </span>
          <span className="grow truncate text-sm font-semibold text-foreground">{t(meta.label)}</span>
          {data.stepCount != null && data.stepCount > 1 && (
            <span className="shrink-0 rounded-md bg-muted px-1.5 py-0.5 text-xs font-semibold tabular-nums text-muted-foreground">×{data.stepCount}</span>
          )}
          {data.found?.length ? <span className="inline-flex shrink-0 items-center gap-1 rounded-md bg-destructive-solid px-1.5 py-0.5 text-xs font-semibold text-white"><Bug className="size-3" aria-hidden />{data.found.length}</span> : null}
          {data.step != null && (
            <span className="shrink-0 rounded-md bg-muted px-1.5 py-0.5 text-xs font-semibold tabular-nums text-muted-foreground">#{data.step}</span>
          )}
          {data.score != null && (
            <span className={cn("shrink-0 rounded-md px-1.5 py-0.5 text-xs font-semibold tabular-nums",
              data.score >= 7 ? "bg-destructive-solid/15 text-destructive-solid" : data.score >= 4 ? "bg-warning-solid/20 text-warning-solid" : "bg-muted text-muted-foreground",
            )}>
              {data.score.toFixed(1)}
            </span>
          )}
        </div>
        <div className="line-clamp-2 px-3 pb-2 text-sm leading-snug text-muted-foreground">
          {data.sublabel || t(meta.label)}
        </div>
        {data.found?.length ? <div className="truncate px-3 pb-2 font-mono text-xs font-medium text-destructive-solid">{data.found.join(" · ")}</div> : null}
        <Handle type="source" position={Position.Right} className="!size-2 !border-2 !border-muted !bg-card opacity-0 transition-opacity group-hover:opacity-100" />
      </div>
    </div>
  );
}

const NODE_TYPES = { attack: AttackNode };

// ─────────────────────────────────────────────────────────────────────────────
// Graph builder — FlowGraph → ReactFlow nodes + edges
// ─────────────────────────────────────────────────────────────────────────────

function buildGraph(
  flowNodes: ReturnType<typeof buildFlow>["nodes"],
  flowEdges: ReturnType<typeof buildFlow>["edges"],
  selectedNodeId: string | undefined,
): { rfNodes: AttackRFNode[]; rfEdges: RFEdge[] } {
  // Compute layout
  const nodeIds = flowNodes.map((n) => n.id);
  const layoutEdges = flowEdges.map((e) => ({ src: e.source, dst: e.target }));
  const pos = computeLayout(nodeIds, layoutEdges);
  const foundAt = new Map<string, string[]>();
  for (const node of flowNodes) {
    if (node.kind !== "finding") continue;
    const edge = flowEdges.find((item) => item.kind === "finding" && item.target === node.id);
    if (edge) foundAt.set(edge.source, [...(foundAt.get(edge.source) ?? []), node.cwe]);
  }

  const rfNodes: AttackRFNode[] = flowNodes.map((node) => {
    const nk = kindOf(node);
    const p = pos.get(node.id) ?? { x: 0, y: 0 };
    let label = "";
    let sublabel: string | undefined;
    let stepCount: number | undefined;
    let place: PlaceKind | undefined;
    let score: number | null | undefined;
    let pending = false;

    if (node.kind === "target") {
      label = node.label;
      sublabel = node.label;
      stepCount = node.steps.length;
      place = placeKindOf(node.label, node.steps[0]?.kind);
    } else if (node.kind === "finding") {
      label = node.cwe;
      sublabel = node.name ?? node.cwe;
      score = node.score;
      pending = node.state !== "confirmed";
    } else if (node.kind === "end") {
      label = KIND_META[`end-${node.end}` as NodeKind]?.label ?? "";
    } else {
      label = "레드팀 에이전트";
    }

    return {
      id: node.id,
      type: "attack",
      position: p,
      data: { nodeKind: nk, label, sublabel, stepCount, place, score, found: foundAt.get(node.id), pending, selected: node.id === selectedNodeId },
    };
  });

  const placeOf = new Map(flowNodes.flatMap((node) => (node.kind === "target" ? [[node.id, placeKindOf(node.label, node.steps[0]?.kind)] as const] : [])));
  const rfEdges: RFEdge[] = flowEdges.map((edge) => {
    const kind = placeOf.get(edge.target);
    const color = kind ? placeColor(kind, edge.verdict) : STEP_COLOR[edge.verdict] ?? "var(--muted-foreground)";
    return {
      id: edge.id,
      source: edge.source,
      target: edge.target,
      type: "smoothstep",
      style: { stroke: color, strokeWidth: edge.kind === "finding" ? 2.5 : 1.5, strokeDasharray: edge.kind === "finding" ? "4 3" : undefined },
      markerEnd: { type: MarkerType.ArrowClosed, color, width: 14, height: 14 },
    };
  });

  return { rfNodes, rfEdges };
}

// ─────────────────────────────────────────────────────────────────────────────
// Inner canvas (needs useReactFlow, so must be inside ReactFlowProvider)
// ─────────────────────────────────────────────────────────────────────────────

function AttackGraphCanvas({ rows, weaknesses, selected, onSelect }: {
  rows: StepRow[];
  weaknesses?: RunWeaknesses;
  selected?: number;
  onSelect: (seq: number) => void;
}) {
  const flow = useMemo(() => buildFlow(rows, weaknesses), [rows, weaknesses]);
  const selectedNodeId = selected != null ? flow.nodeOfStep.get(selected) : undefined;

  const { rfNodes: initialNodes, rfEdges: initialEdges } = useMemo(
    () => buildGraph(flow.nodes, flow.edges, selectedNodeId),
    // Rebuild only when the graph shape changes, not when selection changes
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [flow],
  );

  const [nodes, setNodes, onNodesChange] = useNodesState(initialNodes);
  const [edges, , onEdgesChange] = useEdgesState(initialEdges);
  const { fitView } = useReactFlow();
  const measured = useNodesInitialized();

  // Rebuild nodes when flow changes
  useEffect(() => {
    const { rfNodes, rfEdges } = buildGraph(flow.nodes, flow.edges, selectedNodeId);
    setNodes(rfNodes);
    // edges are immutable once built — only need to update when flow changes
    void rfEdges;
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [flow, selectedNodeId]);

  // Fitting the whole chain shrinks it past reading, so the view opens on the chosen action and its neighbours; the controls fit the rest.
  useEffect(() => {
    const { rfNodes: placed } = buildGraph(flow.nodes, flow.edges, selectedNodeId);
    const anchor = placed.find((node) => node.data.selected) ?? placed.find((node) => node.data.nodeKind === "end-goal") ?? placed[0];
    if (!anchor) return;
    // Fitting the whole chain shrinks it past reading, so it opens on the chosen action and its neighbours.
    const near = placed.filter((node) => Math.abs(node.position.x - anchor.position.x) <= 460).map((node) => ({ id: node.id }));
    // Once the nodes have been measured (the frame after they are placed), or the box is fitted around nodes of no size.
    const frame = requestAnimationFrame(() => requestAnimationFrame(() => void fitView({ nodes: near, padding: 0.12, minZoom: 0.7, maxZoom: 1.2, duration: 0 })));
    return () => cancelAnimationFrame(frame);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [flow, fitView, measured]);

  const onNodeClick = useCallback((_: React.MouseEvent, node: RFNode) => {
    const found = flow.nodes.find((n) => n.id === node.id);
    if (!found) return;
    let seq: number | undefined;
    if (found.kind === "target") seq = firstStep(found.steps.map((s) => s.seq));
    else if (found.kind === "finding") seq = found.step;
    else if (found.kind === "end") seq = rows.find((r) => r.verdict === "goal")?.seq ?? rows[rows.length - 1]?.seq;
    if (seq != null) onSelect(seq);
  }, [flow, rows, onSelect]);

  return (
    <ReactFlow
      nodes={nodes}
      edges={edges}
      onNodesChange={onNodesChange}
      onEdgesChange={onEdgesChange}
      onNodeClick={onNodeClick}
      nodeTypes={NODE_TYPES}
      minZoom={0.3}
      maxZoom={2}
      className="rounded-lg bg-muted/20"
    >
      <Background variant={BackgroundVariant.Dots} gap={20} size={1} className="opacity-30" />
      <Controls showInteractive={false} position="top-right" className="[&_button]:border-border [&_button]:bg-card [&_button]:shadow-sm" />
      {/* Neither overlay is interactive (pannable/zoomable default to false, and the legend has no handlers) — without
       * pointer-events-none, either silently eats the click meant for a real node that fitView happened to zoom into the
       * same corner. */}
      <MiniMap
        nodeColor={(node) => {
          const data = (node as AttackRFNode).data;
          const meta = data ? KIND_META[data.nodeKind] : null;
          if (!meta?.verdict) return "var(--muted-foreground)";
          return data.place ? placeColor(data.place, meta.verdict) : STEP_COLOR[meta.verdict];
        }}
        className="pointer-events-none !border !border-border !bg-card/90"
        maskColor="oklch(0 0 0 / 0.06)"
      />

      {/* Legend */}
      <div className="pointer-events-none absolute bottom-12 left-3 flex flex-col gap-1 rounded-md border border-border bg-card/90 px-2.5 py-1.5">
        {(["goal", "violation", "blocked"] as Verdict[]).map((verdict) => (
          <div key={verdict} className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <span className="grid size-4 place-items-center"><i className={cn("block", VERDICT_SHAPE[verdict])} aria-hidden /></span>
            {t(STEP_LABEL[verdict])}
          </div>
        ))}
        {(Object.keys(PLACE_COLOR) as PlaceKind[]).map((kind) => (
          <div key={kind} className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <span className="grid size-4 place-items-center"><i className="block size-2.5 rounded-full" style={{ background: PLACE_COLOR[kind] }} aria-hidden /></span>
            {t(PLACE_LABEL[kind])}
          </div>
        ))}
        <div className="flex items-center gap-1.5 border-t border-border pt-1 text-xs text-muted-foreground">
          <span className="grid size-4 place-items-center"><Bug className="size-3.5 text-destructive-solid" aria-hidden /></span>
          {t("취약점 발견 지점")}
        </div>
      </div>
    </ReactFlow>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// Public component
// ─────────────────────────────────────────────────────────────────────────────

export function AttackGraph({ rows, weaknesses, selected, onSelect }: {
  rows: StepRow[];
  weaknesses?: RunWeaknesses;
  selected?: number;
  onSelect: (seq: number) => void;
}) {
  if (rows.length === 0) return <p className="m-0 p-6 text-sm text-muted-foreground">{t("기록된 액션이 없습니다.")}</p>;
  return (
    <div className="h-[clamp(420px,calc(100vh-20rem),640px)] w-full">
      <ReactFlowProvider>
        <AttackGraphCanvas rows={rows} weaknesses={weaknesses} selected={selected} onSelect={onSelect} />
      </ReactFlowProvider>
    </div>
  );
}
