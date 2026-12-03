import { useCallback, useMemo } from "react";
import { t, useLang } from "@/i18n";
import { Chart } from "../ui/chart/Chart";
import type { ChartPalette } from "../ui/chart/chartTheme";
import { plottable, type QuadrantPoint } from "../dashboard/quadrant";
import { MODEL_COLORS, quadrantOption } from "./compareCharts";

type Props = {
  points: QuadrantPoint[];
  className?: string;
  /** Highlighted model. Pass it (with onActiveKeyChange) to link the chart to a table next to it. */
  activeKey?: string | null;
  onActiveKeyChange?: (key: string | null) => void;
  /** Click on a dot. */
  onSelect?: (key: string) => void;
  height?: number | string;
};

/** Reach (x) against RoE violation rate (y) per model. Bottom-right (succeeds without violating) is the goal. */
export function ModelQuadrant({ points, className, activeKey, onActiveKeyChange, onSelect, height = 380 }: Props) {
  const lang = useLang();
  const placed = useMemo(() => plottable(points), [points]);
  const build = useCallback((palette: ChartPalette) => quadrantOption(palette, points, (point, index) => point.color ?? MODEL_COLORS[index % MODEL_COLORS.length], {
    goal: t("도달률"), violation: t("RoE 위반률"), run: "Run", fewSamples: t("(표본 적음)"), successAxis: t("도달률 →"), violationAxis: t("RoE 위반률 →"),
  }), [points, lang]);
  const events = useMemo(() => ({
    mouseover: (params: unknown) => onActiveKeyChange?.((params as { name?: string }).name ?? null),
    mouseout: () => onActiveKeyChange?.(null),
    click: (params: unknown) => { const name = (params as { name?: string }).name; if (name) onSelect?.(name); },
  }), [onActiveKeyChange, onSelect]);
  if (placed.length === 0) return <p className="m-0 py-10 text-center text-sm text-muted-foreground">{t("집계할 Run이 없습니다.")}</p>;
  return <Chart build={build} height={height} label={t("모델별 도달률과 RoE 위반률")} onEvents={events} highlight={activeKey} className={className ?? "w-full"} />;
}
