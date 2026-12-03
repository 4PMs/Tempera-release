import { forwardRef, useEffect, useImperativeHandle, useMemo, useRef } from "react";
import { NodeImageProgram } from "@sigma/node-image";
import Graph from "graphology";
import Sigma from "sigma";
import { EdgeArrowProgram } from "sigma/rendering";
import { animateNodes } from "sigma/utils";
import { adjacencyOf, degreeOf, neighborIds, type OntoModel } from "./model.ts";
import type { Point } from "./layout.ts";
import { DENSE_NODES, nodeColor, nodeImage, nodeSize, relationLabel, shortLabel } from "./style.ts";
import { drawLabel, resolveColor, useDark } from "../../../lib/graphCanvas.ts";

export type CanvasHandle = { zoomIn: () => void; zoomOut: () => void; fit: () => void; focus: (id: string) => void };

type View = { selected: string | null; hiddenTypes: Set<string> };

/** The colours of what recedes and of the labels, from the theme's own tokens (resolved when the canvas is built, again when the theme changes). */
const palette = () => ({ node: resolveColor("var(--chart-gray)"), edge: resolveColor("var(--border)"), label: resolveColor("var(--foreground)"), halo: resolveColor("var(--card)"), edgeLabel: resolveColor("var(--muted-foreground)"), pick: resolveColor("var(--foreground)", 0.75) });

/**
 * The graph, drawn by sigma (WebGL) as LightRAG's viewer draws it: discs sized by how connected they are, coloured by entity type, arrows
 * between them. Selecting one keeps its neighbourhood sharp and fades the rest; entities whose chunks are switched off are drawn greyed.
 * A new layout moves the nodes with an animation instead of redrawing.
 */
export const GraphCanvas = forwardRef<CanvasHandle, {
  model: OntoModel;
  types: string[];
  positions: Map<string, Point>;
  selected: string | null;
  hiddenTypes: Set<string>;
  showLabels: boolean;
  showEdgeLabels: boolean;
  onSelect: (id: string | null) => void;
}>(function GraphCanvas({ model, types, positions, selected, hiddenTypes, showLabels, showEdgeLabels, onSelect }, ref) {
  const host = useRef<HTMLDivElement>(null);
  const sigmaRef = useRef<Sigma | null>(null);
  const graphRef = useRef<Graph | null>(null);
  const view = useRef<View>({ selected, hiddenTypes });
  const onSelectRef = useRef(onSelect);
  const stopMove = useRef<(() => void) | null>(null);
  const adjacency = useMemo(() => adjacencyOf(model), [model]);
  const dark = useDark();
  view.current = { selected, hiddenTypes };
  onSelectRef.current = onSelect;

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
    const colours = palette();
    const graph = new Graph({ type: "directed", multi: true });
    // one type means the icon tells nothing; several types keep theirs however many nodes there are
    const dense = model.nodes.length > DENSE_NODES && types.length <= 1;
    for (const node of model.nodes) {
      const at = positions.get(node.id) ?? { x: 0, y: 0 };
      const base = { x: at.x, y: at.y, size: nodeSize(degreeOf(adjacency, node.id), dense), color: resolveColor(nodeColor(node, types)), label: shortLabel(node.label), kind: node.type };
      graph.addNode(node.id, dense ? { ...base, type: "circle" } : { ...base, type: "image", image: nodeImage(node.type, nodeColor(node, types)) });
    }
    for (const edge of model.edges) {
      if (!graph.hasNode(edge.source) || !graph.hasNode(edge.target)) continue;
      graph.addEdgeWithKey(edge.id, edge.source, edge.target, { size: dense ? 0.5 : 1 + Math.min(1.5, Math.log2(1 + edge.weight * 2) / 2), color: resolveColor("var(--muted-foreground)", dense ? 0.12 : edge.enabled ? 0.55 : 0.3), type: edge.relation === "similar" ? "line" : "arrow", label: edge.relation === "similar" ? `${Math.round(edge.weight * 100)}%` : relationLabel(edge.relation) });
    }
    const sigma = new Sigma(graph, container, {
      renderLabels: true,
      renderEdgeLabels: false,
      labelFont: "system-ui, sans-serif",
      labelSize: 12,
      labelWeight: "500",
      labelColor: { color: colours.label },
      defaultDrawNodeLabel: (ctx, data, settings) => drawLabel(ctx, data, settings, colours),
      defaultDrawNodeHover: (ctx, data, settings) => drawLabel(ctx, data, settings, colours),
      edgeLabelSize: 11,
      edgeLabelColor: { color: colours.edgeLabel },
      labelRenderedSizeThreshold: dense ? 9 : 5,
      labelDensity: dense ? 0.4 : 1,
      labelGridCellSize: 100,
      defaultEdgeType: "arrow",
      stagePadding: 90,
      nodeProgramClasses: { image: NodeImageProgram },
      zIndex: true,
      enableEdgeEvents: false,
      edgeProgramClasses: { arrow: EdgeArrowProgram },
      nodeReducer: (id, data) => {
        const state = view.current;
        if (state.hiddenTypes.has(data["kind"] as string)) return { ...data, hidden: true };
        if (state.selected) {
          if (id === state.selected) return { ...data, highlighted: true, forceLabel: true, zIndex: 3 };
          if (neighborIds(adjacency, state.selected).includes(id)) return { ...data, forceLabel: dense, zIndex: 2 };
          return { ...data, type: "circle", image: undefined, color: colours.node, label: null, size: Math.max(dense ? 2 : 4, (data.size ?? 9) * 0.6), zIndex: 0 };
        }
        return data;
      },
      edgeReducer: (key, data) => {
        const state = view.current;
        const ends = graph.extremities(key);
        if (ends.some((end) => state.hiddenTypes.has(graph.getNodeAttribute(end, "kind") as string))) return { ...data, hidden: true };
        if (state.selected) {
          if (ends.includes(state.selected)) return { ...data, color: colours.pick, size: (data.size ?? 1) + 0.8, zIndex: 2 };
          return { ...data, color: colours.edge, size: 0.5, label: null, zIndex: 0 };
        }
        return data;
      },
    });
    sigma.on("clickNode", ({ node }) => onSelectRef.current(node));
    sigma.on("clickStage", () => onSelectRef.current(null));
    sigma.on("enterNode", () => { container.style.cursor = "pointer"; });
    sigma.on("leaveNode", () => { container.style.cursor = "default"; });
    sigmaRef.current = sigma;
    graphRef.current = graph;
    return () => { stopMove.current?.(); sigma.kill(); sigmaRef.current = null; graphRef.current = null; };
    // positions are applied by the effect below; a new model is the only reason to rebuild
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [model, dark]);

  const firstPlacement = useRef(true);
  useEffect(() => {
    const graph = graphRef.current;
    if (!graph) return;
    if (firstPlacement.current) { firstPlacement.current = false; return; }
    stopMove.current?.();
    const targets = Object.fromEntries(graph.nodes().map((id) => [id, positions.get(id) ?? { x: 0, y: 0 }]));
    stopMove.current = animateNodes(graph, targets, { duration: 600 });
    const timer = window.setTimeout(() => sigmaRef.current?.getCamera().animatedReset({ duration: 400 }), 620);
    return () => window.clearTimeout(timer);
  }, [positions]);

  useEffect(() => { sigmaRef.current?.refresh(); }, [selected, hiddenTypes]);
  useEffect(() => { sigmaRef.current?.setSetting("renderLabels", showLabels); }, [showLabels]);
  useEffect(() => { sigmaRef.current?.setSetting("renderEdgeLabels", showEdgeLabels); }, [showEdgeLabels]);

  return <div ref={host} className="absolute inset-0" />;
});
