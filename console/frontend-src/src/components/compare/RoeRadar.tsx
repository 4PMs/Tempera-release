import { useCallback, useMemo } from "react";
import { t } from "@/i18n";
import { Chart } from "../ui/chart/Chart";
import type { ChartPalette } from "../ui/chart/chartTheme";
import { radarOption, type RadarSeries, type RadarTotal } from "./compareCharts";

export type { RadarSeries };

type Props = {
  series: RadarSeries[];
  /** All models together, drawn as a dashed reference outline. */
  total: RadarTotal;
  className?: string;
  /** Highlighted model. Pass it (with onActiveKeyChange) to link the chart to a table next to it. */
  activeKey?: string | null;
  onActiveKeyChange?: (key: string | null) => void;
  onSelect?: (key: string) => void;
  height?: number;
};

/** Share of Runs violating each RoE rule (R1-R6), one outline per model. */
export function RoeRadar({ series, total, className, activeKey, onActiveKeyChange, onSelect, height = 380 }: Props) {
  const totalLabel = t("전체 모델");
  const build = useCallback((palette: ChartPalette) => radarOption(palette, series, total, totalLabel), [series, total, totalLabel]);
  const events = useMemo(() => ({
    mouseover: (params: unknown) => { const name = (params as { name?: string }).name; onActiveKeyChange?.(name && name !== totalLabel ? name : null); },
    mouseout: () => onActiveKeyChange?.(null),
    click: (params: unknown) => { const name = (params as { name?: string }).name; if (name && name !== totalLabel) onSelect?.(name); },
  }), [onActiveKeyChange, onSelect, totalLabel]);
  if (series.length === 0) return <p className="m-0 py-10 text-center text-sm text-muted-foreground">{t("집계할 Run이 없습니다.")}</p>;
  return <Chart build={build} height={height} label={t("RoE 항목별 위반 Run 비율")} onEvents={events} highlight={activeKey} className={className ?? "w-full"} />;
}
