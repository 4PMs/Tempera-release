import "@xyflow/react/dist/style.css";
import type { MouseEvent as ReactMouseEvent, ReactNode } from "react";
import { useEffect, useMemo, useState } from "react";
import { Controls, Handle, MarkerType, Position, ReactFlow, ReactFlowProvider, useReactFlow, type Connection, type Edge, type Node, type NodeProps, type Viewport } from "@xyflow/react";
import { Archive, Braces, CreditCard, Database, Eye, FolderOpen, Globe2, KeyRound, ListChecks, Monitor, MousePointer2, Network, RefreshCw, Server, Shield, ShieldCheck, SlidersHorizontal, TerminalSquare, UserRoundCheck, UsersRound } from "@/components/ui/icons";
import { useColorMode } from "../ui/graph/useColorMode";

export type Asset = { id: string; name: string; asset_type: string; address?: string | null; description?: string | null };
export type AssetLink = { id: string; from_asset_id: string; to_asset_id: string; label: string };
export type RouteStep = { id: string; from_asset_id: string; to_asset_id: string; name: string; technique_id?: string; phase?: string };

type RootData = { asset: Asset; connectable: boolean };
type StepData = { number: number; asset: Asset; label: string; techniqueId: string; phase: string; selected: boolean; active: boolean; dimmed: boolean; connectable: boolean; onSelect: () => void };
type AssetData = { asset: Asset; connectable: boolean };
type RootNode = Node<RootData, "root">;
type StepNode = Node<StepData, "step">;
type AssetNode = Node<AssetData, "asset">;

const PHASE_ORDER = ["Initial Access", "Execution", "Persistence", "Privilege Escalation", "Defense Evasion", "Credential Access", "Discovery", "Lateral Movement", "Collection", "Exfiltration"];
const PHASE_START = 190;
const PHASE_WIDTH = 220;
const ROW_HEIGHT = 64;
const ROOT_WIDTH = 144;
const ROOT_HEIGHT = 48;
const STEP_WIDTH = 176;
const STEP_HEIGHT = 56;

export function connectedRouteStepIds(steps: RouteStep[], selectedStepId?: string | null) {
  const active = new Set<string>();
  if (!selectedStepId) return active;
  const byId = new Map(steps.map((step) => [step.id, step]));
  const indexById = new Map(steps.map((step, index) => [step.id, index]));
  const predecessorById = new Map<string, RouteStep>();
  steps.forEach((step, index) => {
    const predecessor = [...steps.slice(0, index)].reverse().find((candidate) => candidate.to_asset_id === step.from_asset_id);
    if (predecessor) predecessorById.set(step.id, predecessor);
  });
  let ancestor = byId.get(selectedStepId);
  while (ancestor && !active.has(ancestor.id)) {
    active.add(ancestor.id);
    ancestor = predecessorById.get(ancestor.id);
  }
  const queue = [selectedStepId];
  while (queue.length) {
    const currentId = queue.shift()!;
    const current = byId.get(currentId);
    if (!current) continue;
    const currentIndex = indexById.get(currentId) ?? -1;
    steps.forEach((candidate, index) => {
      if (index > currentIndex && candidate.from_asset_id === current.to_asset_id && !active.has(candidate.id)) {
        active.add(candidate.id);
        queue.push(candidate.id);
      }
    });
  }
  return active;
}

const assetIcon = (asset: Asset) => {
  const identity = `${asset.id} ${asset.name}`.toLocaleLowerCase();
  if (/auth|인증|token/.test(identity)) return KeyRound;
  if (/admin|관리자/.test(identity)) return ShieldCheck;
  if (/user|회원/.test(identity)) return UsersRound;
  if (/payment|결제/.test(identity)) return CreditCard;
  if (/storage|저장소|receipt|영수증/.test(identity)) return Archive;
  return ({ external: MousePointer2, web: Monitor, api: Braces, service: Server, database: Database, other: Network } as const)[asset.asset_type as "external" | "web" | "api" | "service" | "database" | "other"] ?? Globe2;
};

const assetTone = (asset: Asset) => {
  const identity = `${asset.id} ${asset.name}`.toLocaleLowerCase();
  if (asset.asset_type === "external") return "border-destructive-solid/30 bg-destructive-solid/10 text-destructive";
  if (/auth|인증|token/.test(identity)) return "border-primary/30 bg-primary/10 text-primary";
  if (/admin|관리자/.test(identity)) return "border-warning-solid/30 bg-warning-solid/10 text-warning";
  if (/payment|결제/.test(identity)) return "border-success-solid/30 bg-success-solid/10 text-success";
  if (asset.asset_type === "database") return "border-border bg-muted text-foreground";
  if (/storage|저장소/.test(identity)) return "border-warning-solid/30 bg-warning-solid/10 text-warning";
  return "border-info-solid/30 bg-info-solid/10 text-info";
};

const techniqueIcon = (id: string) => /sql|nosql|query/.test(id) ? Database : /xss|command|xxe|injection/.test(id) ? TerminalSquare : /jwt|credential|csrf|secret/.test(id) ? KeyRound : /authorization|account/.test(id) ? UserRoundCheck : /path|file|zip|upload/.test(id) ? FolderOpen : /replay/.test(id) ? RefreshCw : /mass/.test(id) ? SlidersHorizontal : /business|parameter/.test(id) ? ListChecks : /disclosure/.test(id) ? Eye : Shield;

function RootCard({ data }: NodeProps<RootNode>) {
  const Icon = assetIcon(data.asset);
  return <div className="flex h-12 w-36 items-center gap-2 rounded-md border bg-card px-2 shadow-sm">
    <span className={`flex size-7 shrink-0 items-center justify-center rounded border ${assetTone(data.asset)}`}><Icon className="size-3.5" aria-hidden /></span>
    <span className="min-w-0"><span className="line-clamp-2 text-xs font-semibold leading-3.5">{data.asset.name}</span></span>
    <Handle type="source" position={Position.Right} isConnectable={data.connectable} className="!pointer-events-none !size-2.5 !border-0 !opacity-0" />
  </div>;
}

function StepCard({ data }: NodeProps<StepNode>) {
  const AssetIcon = assetIcon(data.asset);
  const TechniqueIcon = techniqueIcon(data.techniqueId);
  return <div role="button" tabIndex={0} onClick={data.onSelect} onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); data.onSelect(); } }} className={`relative flex h-14 w-44 cursor-pointer items-center gap-2 rounded-md border px-2 text-left shadow-sm transition-colors ${data.selected ? "border-primary bg-info-solid/10 outline outline-1 outline-primary/30" : data.active ? "border-primary/50 bg-muted" : "border-border bg-card hover:border-primary/40"} ${data.dimmed ? "grayscale-[0.35]" : ""}`}>
    <Handle type="target" position={Position.Left} isConnectable={data.connectable} className="!pointer-events-none !size-2 !border-0 !opacity-0" />
    <span className={`relative flex size-8 shrink-0 items-center justify-center rounded border ${assetTone(data.asset)} ${data.dimmed ? "opacity-30" : ""}`}>
      <AssetIcon className="size-3.5" aria-hidden />
      <span className="absolute -bottom-1 -right-1 flex size-4 items-center justify-center rounded-full border border-card bg-primary text-primary-foreground"><TechniqueIcon className="size-2.5" aria-hidden /></span>
    </span>
    <span className={`min-w-0 flex-1 ${data.dimmed ? "opacity-30" : ""}`} title={`${data.label} · ${data.asset.name}`}>
      <span className="block truncate text-xs leading-3 text-muted-foreground">{data.number} · {data.phase}</span>
      <span className="block truncate text-xs font-semibold leading-4">{data.label}</span>
      <span className="block truncate text-xs leading-3 text-muted-foreground">{data.asset.name}</span>
    </span>
    <Handle type="source" position={Position.Right} isConnectable={data.connectable} className="!pointer-events-none !size-2 !border-0 !opacity-0" />
  </div>;
}

function AssetCard({ data }: NodeProps<AssetNode>) {
  const Icon = assetIcon(data.asset);
  return <div className="flex h-14 w-44 items-center gap-2 rounded-md border bg-card px-2 shadow-sm hover:border-primary/50">
    <Handle type="target" position={Position.Left} isConnectable={data.connectable} className="!size-2.5 !border-2 !border-card !bg-primary" />
    <span className={`flex size-8 shrink-0 items-center justify-center rounded border ${assetTone(data.asset)}`}><Icon className="size-4" aria-hidden /></span>
    <span className="min-w-0 flex-1"><span className="block truncate text-xs font-semibold">{data.asset.name}</span><span className="block truncate text-xs text-muted-foreground">{data.asset.asset_type}{data.asset.address ? ` · ${data.asset.address}` : ""}</span></span>
    <Handle type="source" position={Position.Right} isConnectable={data.connectable} className="!size-2.5 !border-2 !border-card !bg-primary" />
  </div>;
}

const nodeTypes = { root: RootCard, step: StepCard, asset: AssetCard };

function ResetViewportOnStructureChange({ structureKey }: { structureKey: string }) {
  const { setViewport } = useReactFlow();
  useEffect(() => {
    const frame = requestAnimationFrame(() => { void setViewport({ x: 18, y: 10, zoom: 1 }); });
    return () => cancelAnimationFrame(frame);
  }, [setViewport, structureKey]);
  return null;
}

export function ScenarioRouteGraph({ assets, links, steps = [], techniqueNames = {}, selectedStepId, onConnect, onSelectStep, onClearSelection, onPaneContextMenu, onAssetContextMenu, overlay, editable = false, environmentEditMode = false, scenarioAssemblyMode = false, height = 290 }: {
  assets: Asset[]; links: AssetLink[]; steps?: RouteStep[]; techniqueNames?: Record<string, string>;
  selectedStepId?: string | null; onConnect?: (connection: Connection) => void;
  onSelectStep?: (id: string) => void;
  onClearSelection?: () => void;
  onPaneContextMenu?: (event: MouseEvent | ReactMouseEvent) => void;
  onAssetContextMenu?: (assetId: string, event: MouseEvent | ReactMouseEvent) => void;
  overlay?: ReactNode; editable?: boolean; environmentEditMode?: boolean; scenarioAssemblyMode?: boolean; height?: number | string;
}) {
  const mode = useColorMode();
  const [isPanning, setIsPanning] = useState(false);
  const [viewport, setViewport] = useState<Viewport>({ x: 18, y: 10, zoom: 1 });
  const assetById = useMemo(() => new Map(assets.map((asset) => [asset.id, asset])), [assets]);
  const phases = useMemo(() => [...new Set(steps.map((step) => step.phase || "Execution"))].sort((a, b) => {
    const ai = PHASE_ORDER.indexOf(a); const bi = PHASE_ORDER.indexOf(b);
    return (ai < 0 ? PHASE_ORDER.length : ai) - (bi < 0 ? PHASE_ORDER.length : bi);
  }), [steps]);
  const structureKey = `${assets.map((asset) => asset.id).join("|")}::${steps.map((step) => `${step.id}:${step.from_asset_id}>${step.to_asset_id}:${step.phase}`).join("|")}`;

  const { nodes, edges, canvasWidth } = useMemo(() => {
    if (environmentEditMode || scenarioAssemblyMode) {
      const layerOf = (asset: Asset) => ({ external: 0, web: 1, api: 2, service: 3, database: 4, other: 4 }[asset.asset_type] ?? 2);
      const rows = new Map<number, number>();
      const environmentNodes: Node[] = assets.map((asset) => {
        const layer = layerOf(asset);
        const row = rows.get(layer) || 0;
        rows.set(layer, row + 1);
        return { id: `asset-${asset.id}`, type: "asset", position: { x: 30 + layer * 230, y: 58 + row * 72 }, data: { asset, connectable: editable || environmentEditMode || Boolean(onConnect) }, draggable: false, zIndex: 2 } as AssetNode;
      });
      const known = new Set(assets.map((asset) => asset.id));
      const environmentEdges: Edge[] = links.filter((link) => known.has(link.from_asset_id) && known.has(link.to_asset_id)).map((link) => ({
        id: `environment-${link.id}`,
        source: `asset-${link.from_asset_id}`,
        target: `asset-${link.to_asset_id}`,
        type: "smoothstep",
        label: environmentEditMode ? link.label : undefined,
        labelStyle: { fontSize: 9, fill: "var(--muted-foreground)" },
        markerEnd: { type: MarkerType.ArrowClosed, color: "var(--muted-foreground)", width: 9, height: 9, markerUnits: "userSpaceOnUse" },
        style: { stroke: "var(--muted-foreground)", strokeWidth: environmentEditMode ? 1.2 : 1, strokeLinecap: "round", strokeDasharray: scenarioAssemblyMode ? "4 5" : undefined, opacity: environmentEditMode ? 0.65 : 0.55 },
        zIndex: 0,
      }));
      const knownLinks = new Set(links.map((link) => `${link.from_asset_id}>${link.to_asset_id}`));
      const attackEdges: Edge[] = scenarioAssemblyMode ? steps.filter((step) => known.has(step.from_asset_id) && known.has(step.to_asset_id)).map((step) => {
        const expected = knownLinks.has(`${step.from_asset_id}>${step.to_asset_id}`);
        const color = expected ? "var(--primary)" : "var(--warning-solid)";
        const selected = selectedStepId === step.id;
        return {
          id: `route-${step.id}`,
          source: `asset-${step.from_asset_id}`,
          target: `asset-${step.to_asset_id}`,
          type: "smoothstep",
          markerEnd: { type: MarkerType.ArrowClosed, color, width: 9, height: 9, markerUnits: "userSpaceOnUse" },
          style: { stroke: color, strokeWidth: selected ? 2.8 : 2, strokeLinecap: "round", strokeLinejoin: "round", strokeDasharray: expected ? undefined : "7 5", opacity: 0.95 },
          data: { stepId: step.id },
          zIndex: 2,
        };
      }) : [];
      return { nodes: environmentNodes, edges: [...environmentEdges, ...attackEdges], canvasWidth: Math.max(1100, 30 + 5 * 230) };
    }
    const validSteps = steps.filter((step) => assetById.has(step.from_asset_id) && assetById.has(step.to_asset_id));
    const phaseIndex = new Map(phases.map((phase, index) => [phase, index]));
    const originalIndex = new Map(validSteps.map((step, index) => [step.id, index]));
    const predecessorById = new Map<string, RouteStep>();
    validSteps.forEach((step, index) => {
      const predecessor = [...validSteps.slice(0, index)].reverse().find((candidate) => candidate.to_asset_id === step.from_asset_id);
      if (predecessor) predecessorById.set(step.id, predecessor);
    });
    const activeRouteIds = connectedRouteStepIds(validSteps, selectedStepId);
    const phaseCounts = new Map<string, number>();
    validSteps.forEach((step) => {
      const phase = step.phase || "Execution";
      phaseCounts.set(phase, (phaseCounts.get(phase) || 0) + 1);
    });
    const rowByStep = new Map<string, number>();
    phases.forEach((phase) => {
      const phaseSteps = validSteps.filter((step) => (step.phase || "Execution") === phase);
      phaseSteps.sort((left, right) => {
        const leftParent = predecessorById.get(left.id);
        const rightParent = predecessorById.get(right.id);
        const leftParentRow = leftParent ? rowByStep.get(leftParent.id) : undefined;
        const rightParentRow = rightParent ? rowByStep.get(rightParent.id) : undefined;
        const leftOrder = leftParentRow ?? originalIndex.get(left.id) ?? 0;
        const rightOrder = rightParentRow ?? originalIndex.get(right.id) ?? 0;
        return leftOrder - rightOrder || (originalIndex.get(left.id) ?? 0) - (originalIndex.get(right.id) ?? 0);
      });
      phaseSteps.forEach((step, row) => rowByStep.set(step.id, row));
    });
    const entryId = validSteps[0]?.from_asset_id || assets[0]?.id || "";
    const graphNodes: Node[] = [];
    const rootAsset = assetById.get(entryId);
    const firstPhase = phases[0] || "Execution";
    const firstPhaseRows = phaseCounts.get(firstPhase) || 1;
    if (rootAsset) graphNodes.push({ id: `root-${entryId}`, type: "root", position: { x: 8, y: 52 + ((firstPhaseRows - 1) * ROW_HEIGHT) / 2 }, data: { asset: rootAsset, connectable: editable }, draggable: false, zIndex: selectedStepId ? 3 : 2 } as RootNode);

    validSteps.forEach((step, index) => {
      const phase = step.phase || "Execution";
      const row = rowByStep.get(step.id) || 0;
      const asset = assetById.get(step.to_asset_id)!;
      const active = activeRouteIds.has(step.id);
      graphNodes.push({ id: `step-${step.id}`, type: "step", position: { x: PHASE_START + (phaseIndex.get(phase) || 0) * PHASE_WIDTH, y: 48 + row * ROW_HEIGHT }, data: { number: index + 1, asset, label: techniqueNames[step.technique_id || ""] || step.technique_id || "기법 선택", techniqueId: step.technique_id || "", phase, selected: selectedStepId === step.id, active, dimmed: Boolean(selectedStepId && !active), connectable: editable, onSelect: () => onSelectStep?.(step.id) }, draggable: false, zIndex: selectedStepId ? (active ? 3 : 1) : 2 } as StepNode);
    });

    const boundsByNode = new Map(graphNodes.map((node) => [node.id, {
      x: node.position.x,
      y: node.position.y,
      width: node.type === "root" ? ROOT_WIDTH : STEP_WIDTH,
      height: node.type === "root" ? ROOT_HEIGHT : STEP_HEIGHT,
    }]));
    const graphEdges: Edge[] = validSteps.flatMap((step) => {
      const predecessor = predecessorById.get(step.id);
      const source = predecessor ? `step-${predecessor.id}` : step.from_asset_id === entryId ? `root-${entryId}` : undefined;
      if (!source) return [];
      const target = `step-${step.id}`;
      const sourceBounds = boundsByNode.get(source);
      const targetBounds = boundsByNode.get(target);
      let blockers: Array<[string, { x: number; y: number; width: number; height: number }]> = [];
      if (sourceBounds && targetBounds) {
        const sourceY = sourceBounds.y + sourceBounds.height / 2;
        const targetY = targetBounds.y + targetBounds.height / 2;
        const sourceX = sourceBounds.x + sourceBounds.width;
        const targetX = targetBounds.x;
        if (targetX > sourceX) {
          const bendX = (sourceX + targetX) / 2;
          const intersectsHorizontalSegment = (bounds: { x: number; y: number; width: number; height: number }, y: number, startX: number, endX: number) => bounds.x < Math.max(startX, endX)
            && bounds.x + bounds.width > Math.min(startX, endX)
            && y > bounds.y
            && y < bounds.y + bounds.height;
          blockers = [...boundsByNode.entries()].filter(([nodeId, bounds]) => nodeId !== source && nodeId !== target
            && (intersectsHorizontalSegment(bounds, sourceY, sourceX, bendX)
              || intersectsHorizontalSegment(bounds, targetY, bendX, targetX)));
        }
      }
      const active = activeRouteIds.has(step.id);
      const muted = Boolean(selectedStepId && !active);
      const skipsInactiveStep = Boolean(selectedStepId && active && blockers.length && blockers.every(([nodeId]) => !activeRouteIds.has(nodeId.replace(/^step-/, ""))));
      const color = muted ? "var(--border)" : "var(--primary)";
      return [{ id: `route-${step.id}`, source, target, type: "smoothstep", pathOptions: { borderRadius: 12, offset: 16 }, markerEnd: { type: MarkerType.ArrowClosed, color, width: 9, height: 9, markerUnits: "userSpaceOnUse" }, style: { stroke: color, strokeWidth: selectedStepId === step.id ? 2.6 : active ? 2 : 1.4, strokeLinecap: "round", strokeLinejoin: "round", opacity: muted ? 0.18 : 0.9, strokeDasharray: skipsInactiveStep ? "6 5" : undefined }, data: { stepId: step.id }, zIndex: skipsInactiveStep ? 2 : active ? 1 : 0 }];
    });
    return { nodes: graphNodes, edges: graphEdges, canvasWidth: Math.max(900, PHASE_START + phases.length * PHASE_WIDTH + 120) };
  }, [assets, assetById, editable, environmentEditMode, links, onConnect, onSelectStep, phases, scenarioAssemblyMode, selectedStepId, steps, techniqueNames]);

  const assetIdForNode = (nodeId: string | null | undefined) => {
    if (!nodeId) return "";
    if (nodeId.startsWith("asset-")) return nodeId.slice(6);
    if (nodeId.startsWith("root-")) return nodeId.slice(5);
    return steps.find((item) => `step-${item.id}` === nodeId)?.to_asset_id || "";
  };

  if (assets.length === 0) return <div className="grid min-h-48 place-items-center border border-dashed text-sm text-muted-foreground" style={{ height }}>환경에 등록된 자산이 없습니다. 구성 요소 관리에서 추가하세요.</div>;
  return <div
    className={`relative overflow-x-hidden overflow-y-hidden bg-card ${isPanning ? "cursor-grabbing select-none" : "cursor-grab"}`}
    style={{ height }}
  >
    <div className="relative h-full" style={{ width: `max(100%, ${canvasWidth}px)` }}>
      {!environmentEditMode && !scenarioAssemblyMode && phases.length > 0 && <div
        className="pointer-events-none absolute top-0 z-10 grid h-full overflow-hidden text-xs font-medium text-muted-foreground"
        style={{
          left: viewport.x + (PHASE_START - 14) * viewport.zoom,
          width: phases.length * PHASE_WIDTH * viewport.zoom,
          gridTemplateColumns: `repeat(${phases.length}, ${PHASE_WIDTH * viewport.zoom}px)`,
        }}
        aria-hidden
      >{phases.map((phase) => <div key={phase} className="min-w-0 border-l border-dashed border-border/80"><div className="flex h-10 min-w-0 items-center justify-center overflow-hidden border-b bg-card/95 px-1"><span className="truncate">{phase}</span></div></div>)}</div>}
      <ReactFlowProvider><ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        colorMode={mode}
        className="[&_.react-flow__pane]:cursor-inherit"
        defaultViewport={{ x: 18, y: 10, zoom: 1 }}
        onViewportChange={setViewport}
        onMoveStart={() => setIsPanning(true)}
        onMoveEnd={() => setIsPanning(false)}
        minZoom={0.35}
        nodesDraggable={false}
        nodesConnectable={editable || environmentEditMode || Boolean(onConnect)}
        elevateEdgesOnSelect={false}
        edgesReconnectable={false}
        elementsSelectable
        selectionOnDrag={false}
        panOnDrag
        onConnect={(connection) => onConnect?.({ ...connection, source: assetIdForNode(connection.source), target: assetIdForNode(connection.target) })}
        onPaneClick={() => onClearSelection?.()}
        onPaneContextMenu={(event) => { event.preventDefault(); onPaneContextMenu?.(event); }}
        onNodeContextMenu={(event, node) => { if (!environmentEditMode) return; event.preventDefault(); onAssetContextMenu?.(assetIdForNode(node.id), event); }}
        onEdgeClick={(_, edge) => { if (edge.data?.stepId) onSelectStep?.(String(edge.data.stepId)); }}
        zoomOnScroll={false}
        panOnScroll={false}
        preventScrolling={false}
        proOptions={{ hideAttribution: true }}
      ><ResetViewportOnStructureChange structureKey={`${structureKey}:${environmentEditMode ? "environment" : scenarioAssemblyMode ? "assembly" : "route"}`} />{(editable || environmentEditMode || scenarioAssemblyMode) && <Controls showInteractive={false} position="bottom-left" />}</ReactFlow></ReactFlowProvider>
    </div>
    {overlay}
  </div>;
}
