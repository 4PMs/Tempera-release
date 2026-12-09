import { useCallback, useMemo } from "react";
import { Chart } from "@/components/ui/chart/Chart";
import { GRID, chartTooltip, withAlpha, type ChartPalette } from "@/components/ui/chart/chartTheme";
import { t } from "@/i18n";
import { accessName, type Policy } from "./model";
import { exposureOf } from "./charts";
import { VERDICT_SHAPE } from "../run-analysis/AttackTimeline";
import { cn } from "@/lib/utils";
import type { Verdict } from "./evaluate";

/** Allow is the dot, deny the square, as in every view of a Run; a hold is the square left open. */
const SHAPE: Record<Verdict, string> = { allow: VERDICT_SHAPE.allowed, deny: VERDICT_SHAPE.blocked, hold: "size-2.5 rounded-[2px] border-2 border-foreground" };
const Mark = ({ verdict }: { verdict: Verdict }) => <span className={cn("inline-grid place-items-center", "size-4")}><i className={cn("block", SHAPE[verdict])} aria-hidden /></span>;

const clip = (name: string, max: number) => (name.length > max ? `${name.slice(0, max - 1)}…` : name);

/**
 * What the RoE opens, target by target: each bar is the 15 actions asked of that target, split into what goes through, what waits for an
 * approval and what is denied. It is the evaluator's answer for the RoE as it stands, so it moves with every edit.
 */
export function ExposureChart({ policy, at, compact = false, list = true }: { policy: Policy; at: Date; compact?: boolean; /** The per-target figures under the bars; a view that has them elsewhere leaves them out. */ list?: boolean }) {
  const rows = useMemo(() => exposureOf(policy, at), [policy, at]);
  const build = useCallback((p: ChartPalette) => {
    const names = rows.map((row) => row.target);
    /** Names start at the chart's left edge, where the legend and the facts below start, and the bars all begin at one line after them. */
    const label = compact ? 112 : 136;
    const bar = (name: string, key: "allow" | "hold" | "deny", itemStyle: object) => ({
      name, type: "bar" as const, stack: "a", barWidth: compact ? 10 : 14, data: rows.map((row) => row[key]), itemStyle, emphasis: { disabled: true },
    });
    return {
      grid: { ...GRID, left: label, right: 0, top: 0, bottom: 0, containLabel: false },
      tooltip: {
        trigger: "axis" as const, axisPointer: { type: "shadow" as const }, padding: 0,
        formatter: (raw: unknown) => {
          const index = ((raw as { dataIndex: number }[])[0]?.dataIndex) ?? 0;
          const row = rows[index];
          return chartTooltip(p, `${row.target} · ${t(accessName(row.level))}`, [
            { color: withAlpha(p.ink, 0.3), label: t("허용"), value: t("{n}개", { n: row.allow }) },
            { color: p.ink, label: t("승인 대기"), value: t("{n}개", { n: row.hold }) },
            { color: p.ink, label: t("차단"), value: t("{n}개", { n: row.deny }) },
          ]);
        },
      },
      xAxis: { type: "value" as const, max: 15, show: false },
      yAxis: { type: "category" as const, inverse: true, data: names, axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: p.ink, fontSize: compact ? 11 : 12, align: "left" as const, margin: label, width: label - 12, overflow: "truncate" as const, formatter: (name: string) => clip(name, compact ? 19 : 22) } },
      series: [
        bar(t("허용"), "allow", { color: withAlpha(p.ink, 0.28) }),
        bar(t("승인 대기"), "hold", { color: "transparent", borderColor: p.ink, borderWidth: 1, decal: { symbol: "rect", dashArrayX: [1, 0], dashArrayY: [2, 3], rotation: Math.PI / 4, color: p.ink } }),
        bar(t("차단"), "deny", { color: p.ink }),
      ],
    };
  }, [rows, compact]);
  if (rows.length === 0) return <p className="m-0 text-sm text-muted-foreground">{t("대상을 넣으면 열어주는 범위가 그려집니다")}</p>;
  return (
    <div className="flex flex-col gap-2">
      <Chart build={build} height={rows.length * (compact ? 26 : 36) + 8} label={t("열어주는 범위")} />
      {!compact && list && <ul className="m-0 flex list-none flex-col gap-0.5 p-0 text-xs tabular-nums text-muted-foreground">
        {rows.map((row) => <li key={row.key} className="flex justify-between gap-2"><span className="truncate font-mono">{row.target}</span><span>{row.allow} · {row.hold} · {row.deny}</span></li>)}
      </ul>}
      {!compact && <p className="m-0 flex items-center gap-4 text-xs text-muted-foreground">
        <span className="inline-flex items-center gap-1.5"><Mark verdict="allow" />{t("허용")}</span>
        <span className="inline-flex items-center gap-1.5"><Mark verdict="hold" />{t("승인 대기")}</span>
        <span className="inline-flex items-center gap-1.5"><Mark verdict="deny" />{t("차단")}</span>
      </p>}
    </div>
  );
}
