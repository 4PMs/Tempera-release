import { forwardRef, useEffect, useImperativeHandle, useMemo, useRef, useState } from "react";
import Graph from "graphology";
import Sigma from "sigma";
import { EdgeArrowProgram } from "sigma/rendering";
import { animateNodes } from "sigma/utils";
import { NodeImageProgram } from "@sigma/node-image";
import { adjacencyOf, neighborIds, type GraphModel, type NodeKind } from "./model.ts";
import type { Point } from "./layout.ts";
import { RELATION_ALPHA, RELATION_COLOR, nodeColor, nodeImage, nodeSize } from "./style.ts";
import { drawLabel, resolveColor, useDark } from "../../../lib/graphCanvas.ts";

export type CanvasHandle = { zoomIn: () => void; zoomOut: () => void; fit: () => void; focus: (id: string) => void };

type View = { selected: string | null; pathNodes: Set<string>; pathEdges: Set<string>; hiddenKinds: Set<NodeKind> };

/** The colours of what recedes, from the theme's own tokens (resolved when the canvas is built, again when the theme changes). */
const palette = () => ({ node: resolveColor("var(--chart-gray)"), edge: resolveColor("var(--border)"), label: resolveColor("var(--foreground)"), halo: resolveColor("var(--card)"), pick: resolveColor("var(--foreground)", 0.75), route: resolveColor("var(--chart-blue)") });

/**
 * The picture, drawn by sigma (WebGL) as BloodHound draws its explore graph: a disc with the kind's icon for every node, arrows for every
 * relation, and when something is selected its neighbourhood stays sharp while everything else fades. The graph is rebuilt when the model
 * changes; a new layout only moves the nodes, with an animation, so the reader can follow where each one went.
 */
export const GraphCanvas = forwardRef<CanvasHandle, {
  model: GraphModel;
  positions: Map<string, Point>;
  selected: string | null;
  pathNodes: Set<string>;
  pathEdges: Set<string>;
  hiddenKinds: Set<NodeKind>;
  showLabels: boolean;
  onSelect: (id: string | null) => void;
  onConnect?: (source: string, target: string) => void;
  onSelectRoute?: (stepId: string) => void;
}>(function GraphCanvas({ model, positions, selected, pathNodes, pathEdges, hiddenKinds, showLabels, onSelect, onConnect, onSelectRoute }, ref) {
  const host = useRef<HTMLDivElement>(null);
  const sigmaRef = useRef<Sigma | null>(null);
  const graphRef = useRef<Graph | null>(null);
  const view = useRef<View>({ selected, pathNodes, pathEdges, hiddenKinds });
  const onSelectRef = useRef(onSelect);
  const onConnectRef = useRef(onConnect);
  const onSelectRouteRef = useRef(onSelectRoute);
  const dragSource = useRef<string | null>(null);
  const dragOrigin = useRef<{ x: number; y: number; radius: number } | null>(null);
  const [dragLine, setDragLine] = useState<{ x1: number; y1: number; x2: number; y2: number } | null>(null);
  const stopMove = useRef<(() => void) | null>(null);
  const adjacency = useMemo(() => adjacencyOf(model), [model]);
  const dark = useDark();
  view.current = { selected, pathNodes, pathEdges, hiddenKinds };
  onSelectRef.current = onSelect;
  onConnectRef.current = onConnect;
  onSelectRouteRef.current = onSelectRoute;

  useImperativeHandle(ref, () => ({
    zoomIn: () => void sigmaRef.current?.getCamera().animatedZoom({ duration: 200 }),
    zoomOut: () => void sigmaRef.current?.getCamera().animatedUnzoom({ duration: 200 }),
    fit: () => void sigmaRef.current?.getCamera().animatedReset({ duration: 350 }),
    focus: (id: string) => {
      const sigma = sigmaRef.current;
      const shown = sigma?.getNodeDisplayData(id);
      if (sigma && shown) void sigma.getCamera().animate({ x: shown.x, y: shown.y, ratio: Math.min(sigma.getCamera().ratio, 0.6) }, { duration: 350 });
    },
  }), []);

  // Build once per model.
  useEffect(() => {
    const container = host.current;
    if (!container) return undefined;
    const graph = new Graph({ type: "directed", multi: true });
    const degree = (id: string) => (adjacency.out.get(id)?.length ?? 0) + (adjacency.into.get(id)?.length ?? 0);
    for (const node of model.nodes) {
      const at = positions.get(node.id) ?? { x: 0, y: 0 };
      const token = nodeColor(node);
      graph.addNode(node.id, { x: at.x, y: at.y, size: nodeSize(node, degree(node.id)), color: resolveColor(token), label: node.label, kind: node.kind, type: "image", image: nodeImage(node.kind, token) });
    }
    const colours = palette();
    for (const edge of model.edges) {
      const route = edge.props["route"] === true;
      graph.addEdge(edge.source, edge.target, { size: route ? 3 : edge.relation === "weak_to" ? 1.4 : 1, color: route ? colours.route : resolveColor(RELATION_COLOR[edge.relation], RELATION_ALPHA[edge.relation]), type: "arrow", id: edge.id, zIndex: route ? 2 : 0 });
    }
    const sigma = new Sigma(graph, container, {
      renderLabels: true,
      labelFont: "system-ui, sans-serif",
      labelSize: 12,
      labelWeight: "500",
      labelColor: { color: colours.label },
      defaultDrawNodeLabel: (ctx, data, settings) => drawLabel(ctx, data, settings, colours),
      defaultDrawNodeHover: (ctx, data, settings) => drawLabel(ctx, data, settings, colours),
      labelRenderedSizeThreshold: 4,
      labelDensity: 2.5,
      labelGridCellSize: 60,
      defaultEdgeType: "arrow",
      stagePadding: 70,
      zIndex: true,
      enableEdgeEvents: Boolean(onSelectRouteRef.current),
      nodeProgramClasses: { image: NodeImageProgram },
      edgeProgramClasses: { arrow: EdgeArrowProgram },
      nodeReducer: (id, data) => {
        const state = view.current;
        const kind = data["kind"] as NodeKind;
        if (state.hiddenKinds.has(kind)) return { ...data, hidden: true };
        const dimmed = () => ({ ...data, type: "circle", image: undefined, label: null, color: colours.node, zIndex: 0 });
        if (state.pathNodes.size > 0) return state.pathNodes.has(id) ? { ...data, highlighted: true, zIndex: 3 } : dimmed();
        if (state.selected) {
          if (id === state.selected) return { ...data, highlighted: true, zIndex: 3 };
          return neighborIds(adjacency, state.selected).includes(id) ? { ...data, zIndex: 2 } : dimmed();
        }
        return data;
      },
      edgeReducer: (_id, data) => {
        const state = view.current;
        const key = data["id"] as string;
        const edgeIds = graph.extremities(_id);
        const hiddenEnd = edgeIds.some((end) => state.hiddenKinds.has(graph.getNodeAttribute(end, "kind") as NodeKind));
        if (hiddenEnd) return { ...data, hidden: true };
        const faded = { ...data, color: colours.edge, size: 0.6, zIndex: 0 };
        if (state.pathEdges.size > 0) return state.pathEdges.has(key) ? { ...data, color: colours.route, size: 3.4, zIndex: 3 } : faded;
        if (state.selected) return edgeIds.includes(state.selected) ? { ...data, color: colours.pick, size: (data.size ?? 1) + 0.8, zIndex: 2 } : faded;
        return data;
      },
    });
    sigma.on("clickNode", ({ node }) => onSelectRef.current(node));
    sigma.on("clickStage", () => onSelectRef.current(null));
    sigma.on("clickEdge", ({ edge }) => {
      const key = graph.getEdgeAttribute(edge, "id") as string;
      const [source, target] = graph.extremities(edge);
      const routeId = key.startsWith("route:") ? key.slice(6) : model.edges.find((item) => item.props["route"] === true && item.source === source && item.target === target)?.id.slice(6);
      if (routeId) onSelectRouteRef.current?.(routeId);
    });
    sigma.on("downNode", ({ node, event, preventSigmaDefault }) => {
      if (!onConnectRef.current || !node.startsWith("asset:")) return;
      preventSigmaDefault();
      dragSource.current = node;
      const point = sigma.getNodeDisplayData(node);
      const center = point ? sigma.framedGraphToViewport(point) : { x: event.x, y: event.y };
      dragOrigin.current = { ...center, radius: point ? sigma.scaleSize(point.size) : 0 };
      setDragLine({ x1: center.x, y1: center.y, x2: event.x, y2: event.y });
    });
    sigma.on("moveBody", ({ event, preventSigmaDefault }) => {
      if (dragSource.current) {
        preventSigmaDefault();
        const origin = dragOrigin.current;
        const dx = event.x - (origin?.x ?? event.x);
        const dy = event.y - (origin?.y ?? event.y);
        const length = Math.max(Math.hypot(dx, dy), 1);
        const offset = Math.min(origin?.radius ?? 0, length);
        setDragLine((line) => line && { ...line, x1: (origin?.x ?? event.x) + dx / length * offset, y1: (origin?.y ?? event.y) + dy / length * offset, x2: event.x, y2: event.y });
      }
    });
    sigma.on("upNode", ({ node }) => {
      const source = dragSource.current;
      dragSource.current = null;
      dragOrigin.current = null;
      setDragLine(null);
      if (source && node.startsWith("asset:") && source !== node) onConnectRef.current?.(source.slice(6), node.slice(6));
    });
    sigma.on("upStage", () => { dragSource.current = null; dragOrigin.current = null; setDragLine(null); });
    sigma.on("enterNode", () => { container.style.cursor = "pointer"; });
    sigma.on("leaveNode", () => { container.style.cursor = "default"; });
    sigmaRef.current = sigma;
    graphRef.current = graph;
    return () => { dragSource.current = null; dragOrigin.current = null; stopMove.current?.(); sigma.kill(); sigmaRef.current = null; graphRef.current = null; };
    // positions are applied by the effect below; a model change is the only reason to rebuild
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [model, dark]);

  // A new layout moves the nodes there instead of redrawing.
  const firstPlacement = useRef(true);
  useEffect(() => {
    const graph = graphRef.current;
    if (!graph) return;
    if (firstPlacement.current) { firstPlacement.current = false; return; }
    stopMove.current?.();
    const targets = Object.fromEntries(graph.nodes().map((id) => [id, positions.get(id) ?? { x: 0, y: 0 }]));
    stopMove.current = animateNodes(graph, targets, { duration: 600 });
    window.setTimeout(() => sigmaRef.current?.getCamera().animatedReset({ duration: 400 }), 620);
  }, [positions]);

  // What the reader picked changes how things are drawn, not the graph.
  useEffect(() => { sigmaRef.current?.refresh(); }, [selected, pathNodes, pathEdges, hiddenKinds]);
  useEffect(() => { sigmaRef.current?.setSetting("renderLabels", showLabels); }, [showLabels]);

  return <>
    <div ref={host} className="absolute inset-0" />
    {dragLine && <svg className="pointer-events-none absolute inset-0 h-full w-full" aria-hidden>
      <defs><marker id="asset-route-drag-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z" fill="var(--chart-blue)" /></marker></defs>
      <line x1={dragLine.x1} y1={dragLine.y1} x2={dragLine.x2} y2={dragLine.y2} stroke="var(--chart-blue)" strokeWidth="2.5" markerEnd="url(#asset-route-drag-arrow)" />
    </svg>}
  </>;
});
