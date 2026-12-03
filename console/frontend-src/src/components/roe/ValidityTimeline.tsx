import { useCallback, useMemo } from "react";
import { Chart } from "@/components/ui/chart/Chart";
import { chartTooltip, withAlpha, type ChartPalette } from "@/components/ui/chart/chartTheme";
import { t } from "@/i18n";
import { shortDay, shortTime } from "./format";
import { timelineOf } from "./charts";
import type { Policy } from "./model";

/** When the RoE holds and when an exception does, on one time axis with now marked: the period is the long bar, an exception a shorter one under it. */
export function ValidityTimeline({ policy, now }: { policy: Policy; now: Date }) {
  const line = useMemo(() => timelineOf(policy, now), [policy, now]);
  const build = useCallback((p: ChartPalette) => {
    if (!line) return {};
    const bars = line.bars.map((bar) => ({ ...bar, name: bar.kind === "validity" ? t("RoE 유효 기간") : bar.label }));
    const alpha = (kind: string) => (kind === "validity" ? 0.28 : kind === "allow" ? 0.5 : 1);
    return {
      grid: { left: 4, right: 12, top: 20, bottom: 0, containLabel: true },
      tooltip: {
        trigger: "item" as const, padding: 0,
        formatter: (raw: unknown) => {
          const bar = bars[(raw as { dataIndex: number }).dataIndex];
          return chartTooltip(p, bar.name, [{ color: withAlpha(p.ink, alpha(bar.kind)), label: `${shortTime(new Date(bar.start).toISOString())} ~ ${shortTime(new Date(bar.end).toISOString())}`, value: "" }]);
        },
      },
      xAxis: { type: "value" as const, min: 0, max: line.end - line.start, splitNumber: 3, axisLine: { show: false }, axisTick: { show: false }, splitLine: { show: false }, axisLabel: { color: p.muted, fontSize: 11, formatter: (value: number) => shortDay(new Date(line.start + value).toISOString()) } },
      yAxis: { type: "category" as const, inverse: true, data: bars.map((bar) => bar.name), axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: p.ink, fontSize: 12, width: 104, overflow: "truncate" as const } },
      series: [
        // a bar from its start to its end: an invisible one up to the start, then the visible one for the duration
        { type: "bar" as const, stack: "t", barWidth: 10, silent: true, itemStyle: { color: "transparent" }, data: bars.map((bar) => bar.start - line.start) },
        {
          type: "bar" as const, stack: "t", barWidth: 10, itemStyle: { borderRadius: 2 }, emphasis: { disabled: true },
          data: bars.map((bar) => ({ value: bar.end - bar.start, itemStyle: { color: withAlpha(p.ink, alpha(bar.kind)) } })),
          markLine: { silent: true, symbol: "none", animation: false, lineStyle: { color: p.ink, type: "dashed" as const, width: 1 }, label: { formatter: t("지금"), color: p.ink, fontSize: 11, position: "start" as const }, data: [{ xAxis: line.now - line.start }] },
        },
      ],
    };
  }, [line]);
  if (!line) return <p className="m-0 text-sm text-muted-foreground">{t("유효 시작과 종료를 정하면 기간이 그려집니다")}</p>;
  return (
    <div className="flex flex-col gap-2">
      <Chart build={build} height={line.bars.length * 30 + 44} label={t("유효 기간")} />
      <p className="m-0 text-xs text-muted-foreground">{t("회색 = RoE 유효 기간, 옅은 먹색 = 사전 승인을 대신하는 예외, 진한 먹색 = 임시 차단")}</p>
    </div>
  );
}
