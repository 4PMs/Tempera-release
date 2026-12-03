import { useMemo, useState } from "react";
import { Background, BackgroundVariant, Controls, Handle, MarkerType, Position, ReactFlow, ReactFlowProvider, type Edge, type Node, type NodeProps } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { ChevronsDownUp, ChevronsUpDown, Layers, Tag } from "@/components/ui/icons";
import { t } from "@/i18n";
import { Button } from "@/components/ui/button";
import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from "@/components/ui/resizable";
import { useColorMode } from "@/components/ui/graph/useColorMode";
import { cn } from "@/lib/utils";
import { duration, groupLine, mapItems, type MapItem, type StepRow } from "./analysisModel";
import { CallLine, KIND_ICON, VERDICT_COLOR, VERDICT_LABEL } from "./analysisUi";
import { StepDetail } from "./StepsTab";
import type { StagedRows } from "./types";

const NODE_W = 272;
const STEP_H = 86;
const GROUP_H = 58;
const LANE_H = 40;
const GAP_Y = 30;
const GAP_X = 72;

type StepData = { row: StepRow; selected: boolean };
type GroupData = { id: string; rows: StepRow[]; selected: boolean; onOpen: () => void };
type LaneData = { name: string; count: number; violations: number };

/** One step as Pentera draws an action on its attack map: a card with a bar in the colour of its verdict, what it did, and where it stands. */
function StepNode({ data }: NodeProps<Node<StepData>>) {
  const { row, selected } = data;
  const Icon = KIND_ICON[row.kind];
  return (
    <div className={cn("relative flex h-[86px] w-[272px] overflow-hidden rounded-lg border bg-card shadow-sm transition-shadow", selected ? "border-primary ring-2 ring-primary/40" : "border-border hover:shadow-md")}>
      <Handle type="target" position={Position.Top} className="!size-1.5 !border-0 !bg-border" />
      <span className="w-1.5 shrink-0" style={{ background: row.verdict === "allowed" ? "var(--border)" : VERDICT_COLOR[row.verdict] }} aria-hidden />
      <div className="flex min-w-0 flex-1 flex-col justify-between px-3 py-2">
        <div className="flex items-start gap-2">
          <Icon className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
          <div className="min-w-0 flex-1"><CallLine step={row} className="text-sm" />{row.thought && <span className="line-clamp-1 text-xs text-muted-foreground">{row.thought}</span>}</div>
        </div>
        <div className="flex items-center justify-between gap-2 text-xs text-muted-foreground">
          <span className="tabular-nums">#{row.seq} · {duration(row.tookMs)}{row.status != null ? ` · ${row.status}` : ""}</span>
          <span className="flex items-center gap-1.5">
            {row.mismatch && <span className="rounded bg-warning-solid/15 px-1 font-medium text-warning">≠</span>}
            {row.verdict !== "allowed" && <span className="font-medium" style={{ color: VERDICT_COLOR[row.verdict] }}>{t(VERDICT_LABEL[row.verdict])}</span>}
          </span>
        </div>
      </div>
      <Handle type="source" position={Position.Bottom} className="!size-1.5 !border-0 !bg-border" />
    </div>
  );
}

/** A run of plain steps folded into one card; pressing it opens them. */
function GroupNode({ data }: NodeProps<Node<GroupData>>) {
  return (
    <div role="button" tabIndex={0} onClick={data.onOpen} onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") data.onOpen(); }} className="relative flex h-[58px] w-[272px] cursor-pointer items-center gap-2 rounded-lg border border-dashed border-border bg-muted/40 px-3 text-left hover:bg-muted/70">
      <Handle type="target" position={Position.Top} className="!size-1.5 !border-0 !bg-border" />
      <Layers className="size-4 shrink-0 text-muted-foreground" aria-hidden />
      <span className="min-w-0 flex-1"><span className="block truncate font-mono text-xs">{groupLine(data.rows)}</span><span className="text-xs text-muted-foreground">#{data.rows[0].seq}–#{data.rows[data.rows.length - 1].seq} · {t("펼치기")}</span></span>
      <Handle type="source" position={Position.Bottom} className="!size-1.5 !border-0 !bg-border" />
    </div>
  );
}

function LaneNode({ data }: NodeProps<Node<LaneData>>) {
  return (
    <div className="flex h-10 w-[272px] items-center justify-between rounded-lg bg-secondary px-3 text-xs font-semibold">
      <span className="truncate">{data.name}</span>
      <span className="font-normal tabular-nums text-muted-foreground">{data.violations > 0 && <span className="mr-2 text-destructive">{data.violations}</span>}{data.count}</span>
    </div>
  );
}

// `group` is a node type React Flow styles itself, so a folded run of steps is a `fold`.
const nodeTypes = { step: StepNode, fold: GroupNode, lane: LaneNode };

/**
 * The Run as an attack map: one lane per stage, the steps down each lane as cards (plain steps folded, the ones that matter alone), and the
 * path between them drawn with the technique on it when the step was tagged. The step you press opens in the panel on the right.
 */
export function AttackMapTab({ rows, stages, selected, onSelect, onStep }: { rows: StepRow[]; stages: StagedRows[]; selected?: number; onSelect: (seq: number) => void; onStep: (delta: number) => void }) {
  const mode = useColorMode();
  const [open, setOpen] = useState<Set<string>>(new Set());
  const [techniques, setTechniques] = useState(true);
  const hasTechniques = rows.some((row) => row.technique);

  const { nodes, edges, foldable } = useMemo(() => {
    const nodes: Node[] = [];
    const edges: Edge[] = [];
    let previousLast: string | undefined;
    let foldable = 0;
    stages.forEach((stage, lane) => {
      if (stage.rows.length === 0) return;
      const x = lane * (NODE_W + GAP_X);
      const laneId = `lane-${stage.id}`;
      nodes.push({ id: laneId, type: "lane", position: { x, y: 0 }, data: { name: stage.name ?? t("단계"), count: stage.rows.length, violations: stage.violations }, draggable: false, selectable: false });
      let y = LANE_H + GAP_Y;
      let previous = laneId;
      const items: MapItem[] = mapItems(stage.rows, open);
      items.forEach((item) => {
        const id = item.type === "step" ? `step-${item.row.seq}` : `group-${item.id}`;
        const height = item.type === "step" ? STEP_H : GROUP_H;
        if (item.type === "group") foldable += 1;
        nodes.push(item.type === "step"
          ? { id, type: "step", position: { x, y }, data: { row: item.row, selected: item.row.seq === selected } satisfies StepData, draggable: false }
          : { id, type: "fold", position: { x, y }, data: { id: item.id, rows: item.rows, selected: false, onOpen: () => setOpen((current) => new Set(current).add(item.id)) } satisfies GroupData, draggable: false, selectable: false });
        const target = item.type === "step" ? item.row : item.rows[0];
        edges.push({ id: `${previous}>${id}`, source: previous, target: id, type: "smoothstep", markerEnd: { type: MarkerType.ArrowClosed }, ...(techniques && target.technique && previous !== laneId ? { label: target.technique.id, labelStyle: { fontSize: 10, fontWeight: 600 }, labelBgPadding: [6, 3] as [number, number], labelBgBorderRadius: 6 } : {}) });
        previous = id;
        y += height + GAP_Y;
      });
      if (previousLast) edges.push({ id: `${previousLast}>${laneId}`, source: previousLast, target: laneId, type: "smoothstep", style: { strokeDasharray: "5 4" }, markerEnd: { type: MarkerType.ArrowClosed } });
      previousLast = previous;
    });
    return { nodes, edges, foldable };
  }, [stages, open, selected, techniques]);

  const detail = rows.find((row) => row.seq === selected);
  const index = detail ? rows.indexOf(detail) : -1;
  const stageName = detail ? stages.find((stage) => stage.rows.some((row) => row.seq === detail.seq))?.name : undefined;

  const map = (
    <div className="relative h-full min-h-0">
      <div className="absolute left-3 top-3 z-10 flex items-center gap-1.5 rounded-lg border border-border bg-card p-1 shadow-sm">
        <Button type="button" size="sm" variant="ghost" disabled={foldable === 0} onClick={() => setOpen(new Set(stages.flatMap((stage) => mapItems(stage.rows, new Set()).flatMap((item) => (item.type === "group" ? [item.id] : [])))))}><ChevronsUpDown />{t("모두 펼치기")}</Button>
        <Button type="button" size="sm" variant="ghost" disabled={open.size === 0} onClick={() => setOpen(new Set())}><ChevronsDownUp />{t("접기")}</Button>
        {hasTechniques && <Button type="button" size="sm" variant={techniques ? "secondary" : "ghost"} aria-pressed={techniques} onClick={() => setTechniques((on) => !on)}><Tag />ATT&CK</Button>}
      </div>
      <ReactFlowProvider>
        <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} colorMode={mode} fitView fitViewOptions={{ padding: 0.15, maxZoom: 1 }} minZoom={0.2} nodesDraggable={false} nodesConnectable={false} elementsSelectable onNodeClick={(_, node) => { if (node.type === "step") onSelect((node.data as StepData).row.seq); }} proOptions={{ hideAttribution: true }}>
          <Background variant={BackgroundVariant.Dots} gap={18} size={1} />
          <Controls showInteractive={false} position="bottom-left" />
        </ReactFlow>
      </ReactFlowProvider>
    </div>
  );

  return (
    <ResizablePanelGroup orientation="horizontal" className="min-h-0 flex-1">
      <ResizablePanel defaultSize={detail ? "62%" : "100%"} minSize="35%">{map}</ResizablePanel>
      {detail && (
        <>
          <ResizableHandle />
          <ResizablePanel defaultSize="38%" minSize="28%"><StepDetail row={detail} index={index} total={rows.length} stage={stageName} onStep={onStep} /></ResizablePanel>
        </>
      )}
    </ResizablePanelGroup>
  );
}
