import "@xyflow/react/dist/style.css";
import { useEffect, useMemo } from "react";
import { Controls, Handle, Position, ReactFlow, ReactFlowProvider, useReactFlow, type Edge, type Node, type NodeProps } from "@xyflow/react";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";
import { Braces, Flag, FolderOpen, Globe2, KeyRound, Network, Shield, TerminalSquare, UserRoundCheck } from "@/components/ui/icons";
import { useColorMode } from "../ui/graph/useColorMode";
import type { FlowStep, Problem } from "./flowModel";
import { PHASES, phaseLabel, techniqueMeta, type IconKey } from "./techniqueMeta";
import { attackOf } from "./webTaxonomy";
import { techniqueRisk, useCweVectors, type Risk } from "./weaknessInfo";
import { BAND_TEXT } from "./cvss";

const COL = 232;
const ROW = 96;
const HEAD = 48;
const NODE_W = 172;
const NODE_H = 80;

export const TECHNIQUE_ICON: Record<IconKey, typeof Shield> = { injection: Braces, web: Globe2, key: KeyRound, authz: UserRoundCheck, network: Network, file: FolderOpen, shell: TerminalSquare, recon: Network, shield: Shield };

type StepData = { risk?: Risk; step: FlowStep; number: number; label: string; problems: Problem[]; selected: boolean; onSelect: () => void; onOpen: () => void };
type RootData = { title: string };
type PhaseData = { label: string; height: number };
type StepNode = Node<StepData, "step">;

const hidden = { opacity: 0, width: 1, height: 1, minWidth: 0, minHeight: 0, pointerEvents: "none" as const };
// Right and left carry the chain across columns; bottom and top carry it down a column, so a link inside one column does not loop around.
const Ports = () => (<>
  <Handle id="l" type="target" position={Position.Left} style={hidden} isConnectable={false} />
  <Handle id="r" type="source" position={Position.Right} style={hidden} isConnectable={false} />
  <Handle id="t" type="target" position={Position.Top} style={hidden} isConnectable={false} />
  <Handle id="b" type="source" position={Position.Bottom} style={hidden} isConnectable={false} />
</>);

/** A step the way VECTR draws a test case: the technique's icon, its id and its name, with no frame until it is picked. */
function StepCard({ data }: NodeProps<StepNode>) {
  const errors = data.problems.filter((problem) => problem.level === "error").length;
  const meta = techniqueMeta(data.step.technique_id ?? "", data.label);
  const Icon = TECHNIQUE_ICON[meta.icon];
  return (
    <div style={{ width: NODE_W, height: NODE_H }} className={cn("pointer-events-auto relative flex items-center gap-2 rounded-lg px-2 transition-colors", data.selected ? "bg-accent ring-1 ring-primary" : "hover:bg-accent/60")}>
      <Ports />
      <button type="button" aria-pressed={data.selected} onClick={data.onSelect} onDoubleClick={data.onOpen} className="nodrag nopan absolute inset-0 rounded-lg border-0 bg-transparent shadow-none outline-none focus-visible:ring-2 focus-visible:ring-ring" aria-label={`${data.number}. ${data.label || t("공격 기법을 고르세요")}`} />
      <span className="pointer-events-none relative grid size-8 shrink-0 place-items-center text-foreground">
        <Icon className="size-5" aria-hidden />
        {errors > 0 && <i className="absolute -right-0.5 -top-0.5 size-2.5 rounded-full bg-destructive-solid ring-2 ring-background" />}
      </span>
      <span className="pointer-events-none min-w-0 flex-1 text-xs leading-4">
        <span className="block truncate font-mono text-muted-foreground">{data.number} · {data.step.code ?? (data.step.technique_id ? attackOf(data.step.technique_id) : "—")}</span>
        <span className={cn("block break-words text-sm font-medium leading-4 [-webkit-box-orient:vertical] [-webkit-line-clamp:2] [display:-webkit-box] overflow-hidden", (data.step.technique_id || data.step.label) ? "text-foreground" : "text-warning")}>{data.label || t("공격 기법을 고르세요")}</span>
        {data.risk && <span className="block truncate font-mono tabular-nums text-muted-foreground">{data.risk.owasp.slice(0, 3)}{data.risk.score !== null && data.risk.band && <> · <span className={BAND_TEXT[data.risk.band]}>{data.risk.score.toFixed(1)}</span></>}</span>}
      </span>
    </div>
  );
}

/** The scenario's own name at the start of the chain, as VECTR puts the campaign at the root of its escalation path. */
function Root({ data }: NodeProps<Node<RootData, "root">>) {
  return (
    <div className="pointer-events-none flex items-center gap-3" style={{ width: NODE_W - 32 }}>
      <Ports />
      <span className="grid size-8 shrink-0 place-items-center text-foreground"><Flag className="size-5" aria-hidden /></span>
      <span className="min-w-0 overflow-hidden text-sm font-medium leading-snug [-webkit-box-orient:vertical] [-webkit-line-clamp:3] [display:-webkit-box]">{data.title || t("시나리오 이름")}</span>
    </div>
  );
}

/** A tactic's heading over its column, and the dashed rule VECTR draws between tactics. */
function PhaseHead({ data }: NodeProps<Node<PhaseData, "phase">>) {
  return (
    <div className="pointer-events-none relative text-center" style={{ width: NODE_W }}>
      <span className="text-sm text-muted-foreground">{data.label}</span>
      <i className="absolute left-[calc(100%+12px)] top-0 border-l border-dashed border-border" style={{ height: data.height }} aria-hidden />
    </div>
  );
}

const nodeTypes = { step: StepCard, root: Root, phase: PhaseHead };

type Props = { emptyHint?: string; title: string; steps: FlowStep[]; selectedStepId: string | null; problems: Problem[]; techniqueNames: Record<string, string>; onSelectStep: (id: string | null) => void; onOpenStep?: (id: string) => void };

function Inner({ emptyHint, title, steps, selectedStepId, problems, techniqueNames, onSelectStep, onOpenStep }: Props) {
  const mode = useColorMode();
  const flow = useReactFlow();
  const vectors = useCweVectors();
  const { nodes, edges } = useMemo(() => {
    // One column for each tactic that has a step, in the order an intrusion goes through them; the steps of a column stack in the order they were made.
    // A registered scenario has stages, not tactics: it is one column per stage in order, with no tactic headings.
    const flat = steps.some((step) => step.column !== undefined);
    const used = flat ? [] : PHASES.filter((phase) => steps.some((step) => (step.phase || "Execution") === phase));
    const column = (step: FlowStep) => (flat ? step.column ?? 0 : Math.max(0, used.indexOf((step.phase || "Execution") as (typeof PHASES)[number])));
    const stacked = new Map<string, number>();
    const counts = new Map<number, number>();
    for (const step of steps) { const c = column(step); stacked.set(step.id, counts.get(c) ?? 0); counts.set(c, (counts.get(c) ?? 0) + 1); }
    const rows = Math.max(1, ...counts.values());
    const byStep = new Map<string, Problem[]>();
    for (const problem of problems) if (problem.stepId) byStep.set(problem.stepId, [...(byStep.get(problem.stepId) ?? []), problem]);
    const list: Node[] = [
      { id: "root", type: "root", position: { x: 0, y: HEAD + ((rows - 1) * ROW) / 2 + (NODE_H - 32) / 2 }, data: { title } satisfies RootData, draggable: false, selectable: false },
      ...used.map((phase, index): Node => ({ id: `phase:${phase}`, type: "phase", position: { x: (index + 1) * COL, y: 0 }, data: { label: phaseLabel(phase), height: HEAD + rows * ROW - 12 } satisfies PhaseData, draggable: false, selectable: false })),
      ...steps.map((step, index): StepNode => ({ id: step.id, type: "step", draggable: false, position: { x: (column(step) + 1) * COL, y: HEAD + (stacked.get(step.id) ?? 0) * ROW }, data: { risk: techniqueRisk(step.technique_id, vectors), step, number: index + 1, label: step.label ?? techniqueNames[step.technique_id ?? ""] ?? step.technique_id ?? "", problems: byStep.get(step.id) ?? [], selected: step.id === selectedStepId, onSelect: () => onSelectStep(step.id), onOpen: () => onOpenStep?.(step.id) } })),
    ];
    // The chain: the first step follows the scenario, each next one the step before it; a link that breaks a rule is drawn dashed and red.
    const line: Edge[] = steps.map((step, index) => {
      const broken = (byStep.get(step.id) ?? []).some((problem) => problem.level === "error" && ["jump", "no-access"].includes(problem.code));
      const before = index === 0 ? undefined : steps[index - 1]!;
      const down = before !== undefined && column(before) === column(step) && (stacked.get(step.id) ?? 0) > (stacked.get(before.id) ?? 0);
      return { id: `e${index}`, source: before?.id ?? "root", target: step.id, sourceHandle: down ? "b" : "r", targetHandle: down ? "t" : "l", type: "default", style: broken ? { stroke: "var(--destructive)", strokeDasharray: "5 4", strokeWidth: 1.5 } : { stroke: "var(--muted-foreground)", strokeOpacity: 0.5, strokeWidth: 1.5 } };
    });
    return { nodes: list, edges: line };
  }, [title, steps, selectedStepId, problems, techniqueNames, onSelectStep, onOpenStep, vectors]);
  const shape = steps.map((step) => `${step.id}:${step.phase}`).join("|");
  // Picking a step opens its panel beside the flow, which narrows the canvas: the picked node is brought to the middle of what is left, at the size it has.
  useEffect(() => {
    if (!selectedStepId) return undefined;
    const timer = window.setTimeout(() => {
      const node = flow.getNode(selectedStepId);
      if (node) void flow.setCenter(node.position.x + NODE_W / 2, node.position.y + NODE_H / 2, { zoom: Math.max(flow.getZoom(), 0.9), duration: 200 });
    }, 120);
    return () => window.clearTimeout(timer);
  }, [selectedStepId, flow]);
  // Text stays at its real size: the view fits the chain when it can and otherwise opens at the start and scrolls right, as VECTR's escalation path does.
  useEffect(() => {
    const timer = window.setTimeout(async () => {
      await flow.fitView({ padding: 0.1, minZoom: 0.9, maxZoom: 1.2, duration: 0 });
      const view = flow.getViewport();
      if (view.zoom <= 0.91) void flow.setViewport({ x: 24, y: view.y, zoom: view.zoom }, { duration: 150 });
    }, 50);
    return () => window.clearTimeout(timer);
  }, [shape, flow]);
  return (
    <>
    {emptyHint && steps.length === 0 && <p className="pointer-events-none absolute left-[calc(50%+7rem)] top-1/2 z-10 m-0 -translate-y-1/2 text-sm text-muted-foreground">{emptyHint}</p>}
    <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} colorMode={mode} fitView fitViewOptions={{ padding: 0.1, minZoom: 0.9, maxZoom: 1.2 }} minZoom={0.4} maxZoom={1.4} nodesConnectable={false} nodesDraggable={false} elementsSelectable={false} proOptions={{ hideAttribution: true }} onPaneClick={() => onSelectStep(null)}>
      <Controls showInteractive={false} position="bottom-right" />
    </ReactFlow>
    </>
  );
}

/** The scenario drawn as VECTR draws an escalation path: the scenario at the root, one column per tactic, a technique in each step, a line through the order they run. */
export function FlowCanvas(props: Props) {
  return <ReactFlowProvider><div className="relative h-full w-full"><Inner {...props} /></div></ReactFlowProvider>;
}
