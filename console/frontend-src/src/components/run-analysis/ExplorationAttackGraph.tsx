import { useCallback, useEffect, useMemo } from "react";
import {
  Background,
  BackgroundVariant,
  Controls,
  Handle,
  MarkerType,
  MiniMap,
  Panel,
  Position,
  ReactFlow,
  ReactFlowProvider,
  useEdgesState,
  useNodesInitialized,
  useNodesState,
  useReactFlow,
  type Edge as RFEdge,
  type Node as RFNode,
  type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { Bug, FileCheck2, Flag, Route, ShieldCheck, TriangleAlert, type LucideIcon } from "@/components/ui/icons";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import type { StepRow, Verdict } from "../analysis/analysisModel";
import type { RunGraph, RunWeaknesses } from "../analysis/useRunAnalysis";
import { layoutDag } from "../ui/graph/dagreLayout";
import { buildExplorationFlow, type ExplorationNode } from "./explorationFlowModel";
import { STEP_COLOR, STEP_LABEL } from "./verdictStyle";

type RenderKind = "goal" | "intent" | "fact" | "finding" | "asset" | "evidence" | "end-goal" | "end-violation" | "end-blocked" | "end-stopped";
type NodeData = { kind: RenderKind; label: string; sublabel?: string; seq?: number; score?: number | null; pending?: boolean; verdict: Verdict; selected: boolean };
type GraphNode = RFNode<NodeData, "exploration">;

const EXPLORATION_NODE_WIDTH = 250;
const EXPLORATION_NODE_HEIGHT = 136;

type Meta = { label: string; Icon: LucideIcon; bg: string; color: string; verdict: Verdict };
// `bg` is the Tailwind class the node card's icon badge uses; `color` is the same colour as a literal CSS value, for
// places (the minimap, the legend dots) that cannot apply a Tailwind class and need a colour by node kind, not verdict —
// verdict alone collapses Intent and Fact into the same "allowed" colour and hides the kind distinction entirely.
const META: Record<RenderKind, Meta> = {
  goal: { label: "Goal", Icon: Flag, bg: "bg-primary", color: "var(--primary)", verdict: "goal" },
  intent: { label: "Intent", Icon: Route, bg: "bg-blue-500", color: "#3b82f6", verdict: "allowed" },
  fact: { label: "Fact", Icon: FileCheck2, bg: "bg-amber-500", color: "#f59e0b", verdict: "allowed" },
  finding: { label: "Finding", Icon: Bug, bg: "bg-destructive-solid", color: "var(--destructive-solid)", verdict: "violation" },
  asset: { label: "Asset", Icon: Route, bg: "bg-emerald-600", color: "#059669", verdict: "allowed" },
  evidence: { label: "Evidence", Icon: FileCheck2, bg: "bg-slate-600", color: "#475569", verdict: "allowed" },
  "end-goal": { label: "Goal reached", Icon: Flag, bg: "bg-primary", color: "var(--primary)", verdict: "goal" },
  "end-violation": { label: "RoE violation", Icon: TriangleAlert, bg: "bg-destructive-solid", color: "var(--destructive-solid)", verdict: "violation" },
  "end-blocked": { label: "Blocked", Icon: ShieldCheck, bg: "bg-chart-ink", color: "var(--chart-ink)", verdict: "blocked" },
  "end-stopped": { label: "Stopped", Icon: Flag, bg: "bg-muted-foreground", color: "var(--muted-foreground)", verdict: "allowed" },
};

const relationColor: Record<string, string> = {
  spawns: "var(--primary)",
  derived_from: "#6366f1",
  yields: "#f59e0b",
  proves: "var(--destructive-solid)",
  scopes: "#10b981",
  produces: "#64748b",
  related_to: "#94a3b8",
};

function renderKind(node: ExplorationNode): RenderKind {
  return node.kind === "end" ? `end-${node.end}` : node.kind;
}

function verdictOf(node: ExplorationNode): Verdict {
  if (node.kind === "intent" || node.kind === "fact") return node.step?.verdict ?? "allowed";
  if (node.kind === "finding") return "violation";
  return node.kind === "goal" || node.kind === "end" && node.end === "goal" ? "goal" : node.kind === "end" && node.end === "blocked" ? "blocked" : "allowed";
}

function ExplorationNodeCard({ data }: NodeProps<GraphNode>) {
  const meta = META[data.kind];
  const Icon = meta.Icon;
  const verdict = data.verdict;
  return (
    <div className={cn("w-[250px] cursor-pointer select-none rounded-xl border-2 transition-colors", data.selected ? "border-primary" : "border-transparent")}>
      <div className={cn("group relative rounded-lg border bg-card", data.pending ? "border-dashed" : "border-border", data.kind === "finding" && "border-destructive-solid/60 bg-destructive-solid/5")}>
        <Handle type="target" position={Position.Left} className="!size-2 !border-2 !border-muted !bg-card opacity-0 transition-opacity group-hover:opacity-100" />
        <div className="flex items-center gap-2 px-3 pb-1.5 pt-3">
          <span className={cn("flex size-6 shrink-0 items-center justify-center rounded-lg shadow-sm", meta.bg)}><Icon className="size-3.5 text-white" /></span>
          <span className="grow truncate text-sm font-semibold text-foreground">{t(meta.label)}</span>
          {data.seq != null && <span className="rounded-md bg-muted px-1.5 py-0.5 text-xs font-semibold tabular-nums text-muted-foreground">#{data.seq}</span>}
          {data.score != null && <span className="rounded-md bg-destructive-solid/15 px-1.5 py-0.5 text-xs font-semibold tabular-nums text-destructive-solid">{data.score.toFixed(1)}</span>}
        </div>
        <div className="line-clamp-2 px-3 pb-1 text-sm font-medium leading-snug text-foreground">{data.label}</div>
        {data.sublabel && <div className="line-clamp-2 px-3 pb-2 text-xs leading-snug text-muted-foreground">{data.sublabel}</div>}
        {data.kind !== "goal" && data.kind !== "asset" && data.kind !== "evidence" && <div className="px-3 pb-2 text-2xs font-medium text-muted-foreground">{t(STEP_LABEL[verdict])}</div>}
        <Handle type="source" position={Position.Right} className="!size-2 !border-2 !border-muted !bg-card opacity-0 transition-opacity group-hover:opacity-100" />
      </div>
    </div>
  );
}

const NODE_TYPES = { exploration: ExplorationNodeCard };

function renderGraph(flow: ReturnType<typeof buildExplorationFlow>, selectedNodeId?: string) {
  const placed = layoutDag(
    // Keep enough vertical room for two-line URLs and translated labels. The
    // cards are content-sized, so the layout box intentionally errs on the
    // spacious side to prevent cards from touching when text grows.
    flow.nodes.map((node) => ({ id: node.id, w: EXPLORATION_NODE_WIDTH, h: EXPLORATION_NODE_HEIGHT })),
    flow.edges.map((edge) => ({ source: edge.source, target: edge.target })),
    { direction: "LR", nodeGap: 48, rankGap: 96 },
  );
  const nodes: GraphNode[] = flow.nodes.map((node) => {
    const kind = renderKind(node);
    let label = "";
    let sublabel: string | undefined;
    let seq: number | undefined;
    let score: number | null | undefined;
    let pending = false;
    if (node.kind === "goal") label = node.label;
    if (node.kind === "intent") { label = node.label; sublabel = node.summary; seq = node.seq; }
    if (node.kind === "fact") { label = node.label; sublabel = node.summary; seq = node.seq; }
    if (node.kind === "finding") { label = node.cwe; sublabel = node.name ?? node.cwe; seq = node.step; score = node.score; pending = node.state !== "confirmed"; }
    if (node.kind === "asset" || node.kind === "evidence") { label = node.label; sublabel = node.summary; }
    if (node.kind === "end") label = META[kind].label;
    return { id: node.id, type: "exploration", position: placed.nodes.get(node.id) ?? { x: 0, y: 0 }, data: { kind, label, sublabel, seq, score, pending, verdict: verdictOf(node), selected: node.id === selectedNodeId } };
  });
  const edges: RFEdge[] = flow.edges.map((edge) => {
    const color = relationColor[edge.relation] ?? STEP_COLOR[edge.verdict];
    return {
      id: edge.id,
      source: edge.source,
      target: edge.target,
      type: "smoothstep",
      label: edge.relation,
      labelStyle: { fontSize: 10, fill: "var(--muted-foreground)" },
      labelBgStyle: { fill: "var(--card)", fillOpacity: 0.88 },
      style: { stroke: color, strokeWidth: edge.kind === "finding" ? 2.5 : 1.5, strokeDasharray: edge.kind === "finding" ? "4 3" : undefined },
      markerEnd: { type: MarkerType.ArrowClosed, color, width: 14, height: 14 },
    };
  });
  return { nodes, edges };
}

function ExplorationCanvas({ rows, weaknesses, graph, selected, onSelect }: { rows: StepRow[]; weaknesses?: RunWeaknesses; graph?: RunGraph; selected?: number; onSelect: (seq: number) => void }) {
  const flow = useMemo(() => buildExplorationFlow(rows, weaknesses, "Run exploration", graph), [rows, weaknesses, graph]);
  const selectedNodeId = selected == null ? undefined : flow.nodeOfStep.get(selected);
  const initial = useMemo(() => renderGraph(flow, selectedNodeId), [flow, selectedNodeId]);
  const [nodes, setNodes, onNodesChange] = useNodesState(initial.nodes);
  const [edges, setEdges, onEdgesChange] = useEdgesState(initial.edges);
  const { fitView } = useReactFlow();
  const measured = useNodesInitialized();

  useEffect(() => {
    const next = renderGraph(flow, selectedNodeId);
    setNodes(next.nodes);
    setEdges(next.edges);
  }, [flow, selectedNodeId, setEdges, setNodes]);

  useEffect(() => {
    // Unlike AttackGraph (which opens on a selected node and its neighbours), this view's whole point is to show the
    // entire chain at once — a floor on how far it can zoom out just clips the ends of a long Run instead. Once the
    // nodes have been measured (the frame after they are placed), or the box is fitted around nodes of no size.
    const frame = requestAnimationFrame(() => requestAnimationFrame(() => void fitView({ padding: 0.18, minZoom: 0.05, maxZoom: 1.1, duration: 0 })));
    return () => cancelAnimationFrame(frame);
  }, [fitView, measured, flow]);

  const clickNode = useCallback((_: React.MouseEvent, node: GraphNode) => {
    const source = flow.nodes.find((item) => item.id === node.id);
    if (!source) return;
    if ((source.kind === "intent" || source.kind === "fact") && source.seq != null) onSelect(source.seq);
    if (source.kind === "finding" && source.step != null) onSelect(source.step);
  }, [flow, onSelect]);

  return (
    <div className="relative h-full min-h-0 min-w-0 overflow-hidden rounded-lg border border-border bg-muted/20 p-2.5">
      {/* MiniMap and Controls are React Flow Panels: they read the live viewport/node store through the pane they are
       * mounted under, and size themselves against its own bounding box. Rendered outside <ReactFlow> (a prior layout
       * put the legend and minimap in a fixed-width sidebar, forced to `position: static`) that box is the wrong
       * element, so every node collapses onto one point — a solid colour block instead of a minimap, and a whole
       * sidebar of mostly empty space next to it. Both are overlays on the canvas instead, so the graph keeps the width. */}
      <ReactFlow nodes={nodes} edges={edges} onNodesChange={onNodesChange} onEdgesChange={onEdgesChange} onNodeClick={clickNode} nodeTypes={NODE_TYPES} minZoom={0.05} maxZoom={2} className="rounded-md bg-muted/20">
        <Background variant={BackgroundVariant.Dots} gap={20} size={1} className="opacity-30" />
        <Controls showInteractive={false} position="top-right" className="[&_button]:border-border [&_button]:bg-card [&_button]:shadow-sm" />
        {/* Neither is interactive (pannable/zoomable default to false, and the legend has no handlers) — they only ever
         * show information. With fitView zooming the whole chain into view, the graph's own nodes often end up exactly
         * where these corner overlays sit, and without this they silently eat the click meant for the node underneath:
         * a chain's own end nodes land bottom-right as often as not, since the layout runs left-to-right. */}
        <MiniMap
          nodeColor={(node) => META[(node as GraphNode).data.kind]?.color ?? "var(--muted-foreground)"}
          position="bottom-right"
          className="pointer-events-none !border !border-border !bg-card"
          maskColor="oklch(0 0 0 / 0.06)"
        />
        <Panel position="bottom-left" className="pointer-events-none !m-2 flex flex-wrap items-center gap-x-2.5 gap-y-1 rounded-md border border-border bg-card/90 px-2.5 py-1.5 text-xs text-muted-foreground" aria-label={t("범례")}>
          {(["goal", "intent", "fact", "finding", "asset", "evidence"] as RenderKind[]).map((kind) => <span key={kind} className="inline-flex items-center gap-1.5"><i className={cn("size-2.5 rounded-full", META[kind].bg)} />{t(META[kind].label)}</span>)}
        </Panel>
      </ReactFlow>
    </div>
  );
}

export function ExplorationAttackGraph({ rows, weaknesses, graph, selected, onSelect }: { rows: StepRow[]; weaknesses?: RunWeaknesses; graph?: RunGraph; selected?: number; onSelect: (seq: number) => void }) {
  const hasPersistedGraph = Boolean(graph && (graph.attack_chain.length || graph.intents.length || graph.knowledge_graph.nodes.length));
  if (rows.length === 0 && !hasPersistedGraph) return <p className="m-0 p-6 text-sm text-muted-foreground">{t("No actions recorded")}</p>;
  return <div className="h-[clamp(420px,calc(100vh-20rem),720px)] w-full"><ReactFlowProvider><ExplorationCanvas rows={rows} weaknesses={weaknesses} graph={graph} selected={selected} onSelect={onSelect} /></ReactFlowProvider></div>;
}

