import { useEffect, useMemo, useRef, useState } from "react";
import ReactEChartsCoreModule from "echarts-for-react/lib/core";
import * as echarts from "echarts/core";
import { BarChart, CustomChart, HeatmapChart, LineChart, PieChart, RadarChart, SankeyChart, ScatterChart } from "echarts/charts";
import { AriaComponent, DataZoomComponent, GridComponent, LegendComponent, MarkAreaComponent, MarkLineComponent, RadarComponent, TitleComponent, TooltipComponent, VisualMapComponent } from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import type { EChartsOption } from "echarts";
import { tokenColor } from "@/lib/cssColor";
import { baseOption, paletteFrom, type ChartPalette } from "./chartTheme";

// echarts-for-react ships CommonJS: depending on how the bundler interops, the default import is the component or the
// module object holding it as `default`. Take whichever it is.
const ReactEChartsCore = ((ReactEChartsCoreModule as unknown as { default?: typeof ReactEChartsCoreModule }).default ?? ReactEChartsCoreModule) as typeof ReactEChartsCoreModule;

// Only what the console draws is registered, so the rest of ECharts stays out of the bundle.
echarts.use([BarChart, CustomChart, LineChart, PieChart, HeatmapChart, RadarChart, SankeyChart, ScatterChart, AriaComponent, DataZoomComponent, GridComponent, LegendComponent, MarkAreaComponent, MarkLineComponent, RadarComponent, TitleComponent, TooltipComponent, VisualMapComponent, CanvasRenderer]);

/** The palette for the current theme. Re-read when <html> changes its class (light/dark), so charts follow the switch. */
export function useChartPalette(): ChartPalette {
  const [version, setVersion] = useState(0);
  useEffect(() => {
    const observer = new MutationObserver(() => setVersion((value) => value + 1));
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["class", "data-density"] });
    return () => observer.disconnect();
  }, []);
  // `version` is the dependency on purpose: the tokens are read from the DOM, not from React state.
  return useMemo(() => paletteFrom(tokenColor), [version]);
}

type Props = {
  /** The chart's own options. Called with the theme palette; shared options (font, tooltip, colours) are added underneath. */
  build: (palette: ChartPalette) => EChartsOption;
  height: number | string;
  /** What the chart shows, for screen readers. */
  label: string;
  onEvents?: Record<string, (params: unknown) => void>;
  /** A series or data item (by name) to light up from outside the chart, e.g. the row hovered in a table next to it. */
  highlight?: string | null;
  className?: string;
};

/** One chart: ECharts (Apache-2.0) drawn on canvas in the app's colours, resized with its container. */
export function Chart({ build, height, label, onEvents, highlight, className }: Props) {
  const palette = useChartPalette();
  const option = useMemo(() => {
    const base = baseOption(palette);
    const own = build(palette);
    // The tooltip is merged, not replaced: a chart that sets its own keeps the shared ones (in <body>, confined to the window).
    return { ...base, ...own, tooltip: { ...(base.tooltip as object), ...(own.tooltip as object | undefined) } };
  }, [build, palette]);
  const chart = useRef<InstanceType<typeof ReactEChartsCore>>(null);
  // Outside highlight: lit by item name and by series name, so it works for scatter points, radar outlines and lines alike.
  useEffect(() => {
    const instance = chart.current?.getEchartsInstance();
    if (!instance) return;
    instance.dispatchAction({ type: "downplay" });
    if (highlight) {
      instance.dispatchAction({ type: "highlight", name: highlight });
      instance.dispatchAction({ type: "highlight", seriesName: highlight });
    }
  }, [highlight, option]);
  return (
    <div role="img" aria-label={label} className={className}>
      <ReactEChartsCore ref={chart} echarts={echarts} option={option} notMerge style={{ height, width: "100%" }} onEvents={onEvents} opts={{ renderer: "canvas" }} />
    </div>
  );
}
