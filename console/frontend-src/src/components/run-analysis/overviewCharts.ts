import type { EChartsOption } from "echarts";
import { GRID, categoryAxis, chartTooltip, valueAxis, withAlpha, type ChartPalette } from "../ui/chart/chartTheme.ts";
import type { Verdict } from "../analysis/analysisModel.ts";
import type { StepSeconds, TokenCall } from "./overviewModel.ts";

/** Shared verdict colours: goal uses the app accent, violations are red, blocks are warning amber, and allowed steps are quiet neutral. */
export const verdictColor = (p: ChartPalette): Record<Verdict, string> => ({ goal: p.primary, violation: p.danger, blocked: p.warning, allowed: withAlpha(p.neutral, 0.55) });

const clock = (seconds: number) => (seconds >= 60 ? `${Math.floor(seconds / 60)}m ${Math.round(seconds % 60)}s` : `${seconds < 10 ? seconds.toFixed(1) : Math.round(seconds)}s`);

/** Where the time went: a bar per step, as tall as the time the agent spent on it, in the colour of how the step was judged. */
export function durationOption(p: ChartPalette, steps: StepSeconds[], labels: { step: string; verdict: Record<Verdict, string> }): EChartsOption {
  const color = verdictColor(p);
  return {
    grid: { ...GRID, top: 8, bottom: 22 },
    tooltip: {
      trigger: "axis", padding: 0, axisPointer: { type: "shadow", shadowStyle: { color: p.border, opacity: 0.35 } },
      formatter: (params: unknown) => {
        const step = steps[(params as { dataIndex: number }[])[0]?.dataIndex ?? -1];
        return step ? chartTooltip(p, `${labels.step} #${step.seq + 1}`, [{ color: color[step.verdict], label: labels.verdict[step.verdict], value: clock(step.seconds) }]) : "";
      },
    },
    xAxis: { ...categoryAxis(p, steps.map((step) => String(step.seq + 1))), axisLabel: { color: p.muted, hideOverlap: true, interval: 0 } },
    yAxis: { ...valueAxis(p), minInterval: 0, axisLabel: { color: p.muted, formatter: (value: number) => clock(value) } },
    series: [{ type: "bar", barMaxWidth: 22, data: steps.map((step) => ({ value: step.seconds, itemStyle: { color: color[step.verdict], borderRadius: [3, 3, 0, 0] } })) }],
  };
}

/** What each model call took in and gave out, stacked: the input the agent had to read and the answer it wrote. */
export function tokenOption(p: ChartPalette, calls: TokenCall[], labels: { prompt: string; completion: string; call: string }): EChartsOption {
  return {
    grid: { ...GRID, top: 8, bottom: 22 },
    tooltip: {
      trigger: "axis", padding: 0, axisPointer: { type: "shadow", shadowStyle: { color: p.border, opacity: 0.35 } },
      formatter: (params: unknown) => {
        const call = calls[(params as { dataIndex: number }[])[0]?.dataIndex ?? -1];
        return call ? chartTooltip(p, `${labels.call} ${call.n}`, [{ color: withAlpha(p.neutral, 0.5), label: labels.prompt, value: call.prompt.toLocaleString() }, { color: p.primary, label: labels.completion, value: call.completion.toLocaleString() }]) : "";
      },
    },
    xAxis: { ...categoryAxis(p, calls.map((call) => String(call.n))), axisLabel: { color: p.muted, hideOverlap: true } },
    yAxis: { ...valueAxis(p), minInterval: 0, axisLabel: { color: p.muted, formatter: (value: number) => (value >= 1000 ? `${Math.round(value / 100) / 10}k` : String(value)) } },
    series: [
      { name: labels.prompt, type: "bar", stack: "tokens", barMaxWidth: 22, itemStyle: { color: withAlpha(p.neutral, 0.5) }, data: calls.map((call) => call.prompt) },
      { name: labels.completion, type: "bar", stack: "tokens", barMaxWidth: 22, itemStyle: { color: p.primary, borderRadius: [3, 3, 0, 0] }, data: calls.map((call) => call.completion) },
    ],
  };
}
