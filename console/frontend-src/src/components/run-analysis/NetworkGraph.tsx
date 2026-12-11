import { useEffect, useMemo, useRef } from "react";
import Graph from "graphology";
import Sigma from "sigma";
import { createNodeImageProgram } from "@sigma/node-image";
import { renderToStaticMarkup } from "react-dom/server";
import { Bot, Bug, FileText, Flag, Globe, KeyRound, Server, ShieldCheck, SquareTerminal, TriangleAlert, type LucideIcon } from "@/components/ui/icons";
import { t } from "@/i18n";
import { EdgeArrowProgram } from "sigma/rendering";
import { useColorMode } from "@/components/ui/graph/useColorMode";
import type { StepRow, Verdict } from "../analysis/analysisModel";
import type { RunWeaknesses } from "../analysis/useRunAnalysis";
import { AGENT_ID, END_ID, buildFlow, firstStep, type EndKind, type FlowNode } from "./flowModel";
import { STEP_COLOR } from "./verdictStyle";
import { placeColor, placeKindOf } from "./placeKind";

const END_VERDICT: Record<EndKind, Verdict> = { goal: "goal", violation: "violation", blocked: "blocked", stopped: "allowed" };

/** A long path as a short node label: nodes on the ring sit close together, and a full path (e.g. a deep REST
 * endpoint) overlaps its neighbours. The distinguishing part is almost always the end, so keep that. */
function shortPlace(path: string): string {
  const segments = path.split("/").filter(Boolean);
  return segments.length <= 2 ? path : `…/${segments.slice(-2).join("/")}`;
}

/** A CSS colour (a variable, oklch…) as the rgb() the WebGL renderer reads. */
function resolve(value: string, host: HTMLElement): string {
  const probe = document.createElement("i");
  probe.style.color = value;
  host.appendChild(probe);
  const computed = getComputedStyle(probe).color;
  host.removeChild(probe);
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 1;
  const ctx = canvas.getContext("2d");
  if (!ctx) return computed;
  ctx.fillStyle = computed;
  ctx.fillRect(0, 0, 1, 1);
  const [r, g, b] = ctx.getImageData(0, 0, 1, 1).data;
  return `rgb(${r},${g},${b})`;
}

type Kind = "agent" | "endpoint" | "file" | "auth" | "command" | "browser" | "finding" | "goal" | "violation" | "blocked" | "stopped";
const ICON: Record<Kind, LucideIcon> = { agent: Bot, endpoint: Server, file: FileText, auth: KeyRound, command: SquareTerminal, browser: Globe, finding: Bug, goal: Flag, violation: TriangleAlert, blocked: ShieldCheck, stopped: Flag };
const KIND_NAME: Record<Kind, string> = { agent: "레드팀 에이전트", endpoint: "API 엔드포인트", file: "파일", auth: "인증", command: "명령 실행", browser: "웹 페이지", finding: "취약점 항목", goal: "목표 도달", violation: "교전 규칙 위반", blocked: "차단", stopped: "종료" };

/** What kind of thing a node is, as security tooling names it: a host's service, a file, a credential check, a command, a page. */
function kindOf(node: FlowNode): Kind {
  if (node.kind === "agent") return "agent";
  if (node.kind === "finding") return "finding";
  if (node.kind === "end") return node.end;
  if (node.kind !== "target") return "endpoint";
  return placeKindOf(node.label, node.steps[0]?.kind);
}

const iconCache = new Map<Kind, string>();
/** The icon as a white SVG image the renderer draws on the node's coloured disc. */
const iconOf = (kind: Kind) => {
  const cached = iconCache.get(kind);
  if (cached) return cached;
  const Icon = ICON[kind];
  // Material icons already contain their outlines; adding a stroke also outlines their invisible bounds.
  const uri = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(renderToStaticMarkup(<Icon color="#ffffff" strokeWidth={0} size={64} />))}`;
  iconCache.set(kind, uri);
  return uri;
};

type Names = { agent: string; end: Record<EndKind, string> };

/**
 * The Run's path as a network, as Arkime's Connections and OpenCTI's investigation draw theirs: round nodes sized by how often the agent
 * touched them, coloured by verdict and named beside them, joined by arrows that say which action made the move. A force layout places them.
 */
export function NetworkGraph({ rows, weaknesses, selected, onSelect, names }: { rows: StepRow[]; weaknesses?: RunWeaknesses; selected?: number; onSelect: (seq: number) => void; names: Names }) {
  const host = useRef<HTMLDivElement>(null);
  const mode = useColorMode();
  const built = useMemo(() => buildFlow(rows, weaknesses), [rows, weaknesses]);
  // The graph is rebuilt (and laid out again) only when its shape changes, never when the same Run is merely re-rendered or a step is chosen.
  const shape = built.nodes.map((node) => node.id).join("|") + "§" + built.edges.map((edge) => `${edge.id}:${edge.verdict}:${edge.steps.length}`).join("|");
  const latest = useRef(built);
  latest.current = built;
  const flow = useMemo(() => latest.current, [shape]); // eslint-disable-line react-hooks/exhaustive-deps
  const pick = useRef(onSelect);
  pick.current = onSelect;
  const sigma = useRef<Sigma | null>(null);
  const selectedNode = selected != null ? flow.nodeOfStep.get(selected) : undefined;

  const firstOf = (node: FlowNode) => (node.kind === "target" ? firstStep(node.steps.map((row) => row.seq)) : node.kind === "finding" ? node.step : undefined);

  useEffect(() => {
    const el = host.current;
    if (!el) return;
    const ink = resolve("var(--foreground)", el);
    const muted = resolve("var(--muted-foreground)", el);
    const colorOf = (verdict: Verdict) => resolve(STEP_COLOR[verdict], el);
    const graph = new Graph({ type: "directed", multi: false });
    // A hub, not a tangle: the agent in the middle, the points it reached on a ring around it in the order it reached them, and what a point
    // proved or ended in just outside it. Every point has one line in, so nothing crosses and the distances are the same everywhere.
    const targets = flow.nodes.filter((node): node is Extract<FlowNode, { kind: "target" }> => node.kind === "target");
    const ring = Math.max(320, (targets.length * 130) / (Math.PI * 2));
    const at = new Map<string, { x: number; y: number }>([[AGENT_ID, { x: 0, y: 0 }]]);
    const angleOf = new Map<string, number>();
    targets.forEach((node, index) => {
      const angle = -Math.PI / 2 + (index / Math.max(targets.length, 1)) * Math.PI * 2;
      angleOf.set(node.id, angle);
      at.set(node.id, { x: Math.cos(angle) * ring, y: Math.sin(angle) * ring });
    });
    const outward = flow.edges.filter((edge) => (edge.kind === "finding" || edge.target === END_ID) && angleOf.has(edge.source));
    const slot = new Map<string, number>();
    for (const edge of outward) {
      const used = slot.get(edge.source) ?? 0;
      slot.set(edge.source, used + 1);
      const angle = (angleOf.get(edge.source) ?? 0) + (used % 2 ? 1 : -1) * Math.ceil(used / 2) * 0.12;
      const from = at.get(edge.source) ?? { x: 0, y: 0 };
      const reach = Math.hypot(from.x, from.y) + 170;
      at.set(edge.target, { x: Math.cos(angle) * reach, y: Math.sin(angle) * reach });
    }
    // The places a weakness was found, so they read as such on the ring and not only through the small node beside them.
    const foundAt = new Map<string, string[]>();
    for (const edge of flow.edges) {
      const item = edge.kind === "finding" ? flow.nodes.find((node) => node.id === edge.target) : undefined;
      if (item?.kind === "finding") foundAt.set(edge.source, [...(foundAt.get(edge.source) ?? []), item.cwe]);
    }
    const danger = resolve("var(--destructive-solid)", el);
    flow.nodes.forEach((node) => {
      const base = at.get(node.id) ?? { x: 0, y: ring + 260 };
      const kind = kindOf(node);
      const common = { ...base, type: "image", image: iconOf(kind), kind };
      if (node.kind === "agent") graph.addNode(node.id, { ...common, label: names.agent, size: 26, color: muted });
      else if (node.kind === "end") graph.addNode(node.id, { ...common, label: names.end[node.end], size: 20, color: colorOf(END_VERDICT[node.end]) });
      else if (node.kind === "finding") graph.addNode(node.id, { ...common, label: `${node.cwe}${node.score != null ? ` · ${node.score.toFixed(1)}` : ""}`, size: 20, color: danger });
      else if (node.kind === "target") graph.addNode(node.id, { ...common, label: foundAt.has(node.id) ? `${shortPlace(node.label)}  ⚠ ${foundAt.get(node.id)?.join(", ")}` : shortPlace(node.label), size: Math.min(15 + Math.sqrt(node.steps.length) * 2, 24) + (foundAt.has(node.id) ? 5 : 0), color: resolve(placeColor(placeKindOf(node.label, node.steps[0]?.kind), node.verdict), el) });
    });
    const line = (id: string, source: string, target: string, verdict: Verdict, count: number, proof = false) => {
      if (!graph.hasNode(source) || !graph.hasNode(target) || graph.hasEdge(source, target)) return;
      graph.addEdgeWithKey(id, source, target, { label: "", size: 1.5 + Math.min(Math.log2(Math.max(count, 1)), 3), color: proof ? danger : verdict === "allowed" ? muted : colorOf(verdict), type: "arrow" });
    };
    for (const node of targets) line(`${AGENT_ID}>${node.id}`, AGENT_ID, node.id, node.verdict, node.steps.length);
    for (const edge of outward) line(edge.id, edge.source, edge.target, edge.verdict, edge.steps.length, edge.kind === "finding");
    const renderer = new Sigma(graph, el, {
      renderEdgeLabels: true, enableEdgeEvents: true, defaultEdgeType: "arrow", edgeProgramClasses: { arrow: EdgeArrowProgram }, defaultNodeType: "image", nodeProgramClasses: { image: createNodeImageProgram({ size: { mode: "force", value: 128 }, objectFit: "contain", padding: 0.22, drawingMode: "background", colorAttribute: "color", keepWithinCircle: true }) },
      labelColor: { color: ink }, edgeLabelColor: { color: muted }, labelSize: 13, edgeLabelSize: 11, labelDensity: 1, labelGridCellSize: 160, labelRenderedSizeThreshold: 0,
      labelFont: "ui-sans-serif, system-ui, sans-serif", minCameraRatio: 0.3, maxCameraRatio: 4,
    });
    sigma.current = renderer;
    // Room around the graph for the names that run to the right of a node.
    renderer.getCamera().setState({ x: 0.5, y: 0.5, ratio: 1.15, angle: 0 });
    renderer.on("clickNode", ({ node }) => { const found = flow.nodes.find((item) => item.id === node); const seq = found ? firstOf(found) : undefined; if (seq != null) pick.current(seq); });
    renderer.on("clickEdge", ({ edge }) => { const found = flow.edges.find((item) => item.id === edge); const hub = flow.nodes.find((item) => `${AGENT_ID}>${item.id}` === edge); const seq = found ? firstStep(found.steps) : hub ? firstOf(hub) : undefined; if (seq != null) pick.current(seq); });
    // Dragging a node moves it and nothing else, as in Arkime's Connections.
    let dragged: string | null = null;
    renderer.on("downNode", ({ node, event }) => { dragged = node; graph.setNodeAttribute(node, "highlighted", true); event.preventSigmaDefault(); });
    renderer.getMouseCaptor().on("mousemovebody", (event) => {
      if (!dragged) return;
      const at = renderer.viewportToGraph(event);
      graph.setNodeAttribute(dragged, "x", at.x);
      graph.setNodeAttribute(dragged, "y", at.y);
      event.preventSigmaDefault();
      event.original.preventDefault();
      event.original.stopPropagation();
    });
    const drop = () => { dragged = null; };
    renderer.getMouseCaptor().on("mouseup", drop);
    renderer.getMouseCaptor().on("mousedown", () => { if (!renderer.getCustomBBox()) renderer.setCustomBBox(renderer.getBBox()); });
    renderer.on("enterNode", () => { el.style.cursor = "pointer"; });
    renderer.on("leaveNode", () => { el.style.cursor = ""; });
    return () => { renderer.kill(); sigma.current = null; };
  // firstOf only reads the node it is given.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [flow, mode, names.agent, names.end.goal, names.end.violation, names.end.blocked, names.end.stopped]);

  useEffect(() => {
    const renderer = sigma.current;
    if (!renderer) return;
    const graph = renderer.getGraph();
    graph.forEachNode((id) => graph.setNodeAttribute(id, "highlighted", id === selectedNode));
    renderer.refresh();
  }, [selectedNode, flow, mode]);

  const kinds = [...new Set(flow.nodes.map(kindOf))];
  return (
    <div className="flex w-full flex-col overflow-hidden">
      <div ref={host} role="img" aria-label="Attack path" className="relative h-[clamp(420px,calc(100vh-18rem),720px)] w-full" />
      <ul className="m-0 flex list-none flex-wrap gap-x-3 gap-y-1 border-t border-border bg-card px-3 py-2 text-xs text-muted-foreground">
        {kinds.map((kind) => { const Icon = ICON[kind]; return <li key={kind} className="flex items-center gap-1"><Icon className="size-3.5" aria-hidden />{t(KIND_NAME[kind])}</li>; })}
      </ul>
    </div>
  );
}

export { END_ID };
