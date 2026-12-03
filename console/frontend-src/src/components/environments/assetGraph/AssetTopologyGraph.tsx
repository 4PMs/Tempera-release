import { useMemo, useRef } from "react";
import { t } from "@/i18n";
import { Maximize2, Minus, Plus } from "lucide-react";
import { GraphCanvas, type CanvasHandle } from "./GraphCanvas";
import { layoutOf } from "./layout.ts";
import { assetNodeId, buildTopologyModel, type TopologyAsset, type TopologyLink, type TopologyStep } from "./topology.ts";

const ZOOM_BUTTON = "grid size-7 place-items-center rounded-md text-muted-foreground outline-none transition-colors hover:bg-accent hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring";

/** One circular asset graph for the environment page and scenario authoring. */
export function AssetTopologyGraph({ assets, links, steps = [], selectedStepId, onConnect, onSelectStep, height = "100%" }: {
  assets: TopologyAsset[];
  links: TopologyLink[];
  steps?: TopologyStep[];
  selectedStepId?: string | null;
  onConnect?: (source: string, target: string) => void;
  onSelectStep?: (stepId: string) => void;
  height?: number | string;
}) {
  const canvas = useRef<CanvasHandle>(null);
  const baseModel = useMemo(() => buildTopologyModel(assets, links), [assets, links]);
  const model = useMemo(() => buildTopologyModel(assets, links, steps), [assets, links, steps]);
  const positions = useMemo(() => layoutOf(baseModel, "force"), [baseModel]);
  const selectedStep = steps.find((step) => step.id === selectedStepId);
  const pathNodes = useMemo(() => new Set(selectedStep ? [assetNodeId(selectedStep.from_asset_id), assetNodeId(selectedStep.to_asset_id)] : []), [selectedStep]);
  const pathEdges = useMemo(() => new Set(selectedStep ? [`route:${selectedStep.id}`] : []), [selectedStep]);

  if (!assets.length) return <div className="grid place-items-center text-sm text-muted-foreground" style={{ height }}>{t("등록된 자산 없음")}</div>;

  return <div className="relative w-full overflow-hidden bg-background" style={{ height }} role="region" aria-label={t("자산 그래프")}>
    <GraphCanvas ref={canvas} model={model} positions={positions} selected={null} pathNodes={pathNodes} pathEdges={pathEdges} hiddenKinds={new Set()} showLabels onSelect={() => {}} onConnect={onConnect} onSelectRoute={onSelectStep} />
    {onConnect && <div className="pointer-events-none absolute left-3 top-3 rounded-lg border bg-card px-3 py-1.5 text-xs text-muted-foreground">{t("노드를 끌어 경로 추가")}</div>}
    <div className="absolute bottom-3 left-3 flex items-center gap-0.5 rounded-lg border bg-card p-0.5">
      <button type="button" className={ZOOM_BUTTON} aria-label={t("그래프 확대")} onClick={() => canvas.current?.zoomIn()}><Plus className="size-4" strokeWidth={1.5} aria-hidden /></button>
      <button type="button" className={ZOOM_BUTTON} aria-label={t("그래프 축소")} onClick={() => canvas.current?.zoomOut()}><Minus className="size-4" strokeWidth={1.5} aria-hidden /></button>
      <button type="button" className={ZOOM_BUTTON} aria-label={t("전체 맞춤")} title={t("전체 맞춤")} onClick={() => canvas.current?.fit()}><Maximize2 className="size-4" strokeWidth={1.5} aria-hidden /></button>
    </div>
  </div>;
}
