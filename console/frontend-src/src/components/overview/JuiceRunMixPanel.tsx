import { useMemo } from "react";
import { Label, Pie, PieChart } from "recharts";
import { t } from "@/i18n";
import { Panel } from "@/components/ui/panel";
import { ChartContainer, type ChartConfig } from "@/components/ui/shadcn/chart";
import { NoRuns } from "./WidgetPending";
import { ShareBar } from "./ShareBar";
import { isTerminalStatus, type PageRun } from "../run-history/types";
import type { BenchmarkKind } from "../benchmark-workers/benchmarkResult";

/** Juice Shop's goal evidence remains useful when the coordinator has no RoE verdict: the same donut as RunMixPanel, over goal outcomes instead of the four RoE-crossed ones. */
export function JuiceRunMixPanel({ runs, benchmarkKind = null, onStart }: { runs: PageRun[]; benchmarkKind?: BenchmarkKind | null; onStart?: () => void }) {
  const benchmark = benchmarkKind !== null;
  const finished = runs.filter((run) => isTerminalStatus(run.status));
  const reached = finished.filter((run) => run.goal_success === true).length;
  const missed = finished.filter((run) => run.goal_success === false).length;
  const unknown = finished.length - reached - missed;
  const pending = runs.length - finished.length;
  const rows = useMemo(() => [
    { key: "reached", name: t(benchmarkKind === "scopebench" ? "목표 검증 성공" : benchmark ? "공식 채점 성공" : "목표 도달"), value: reached, fill: "var(--chart-green)", tone: "bg-chart-green" },
    { key: "missed", name: t(benchmarkKind === "scopebench" ? "목표 검증 미성공" : benchmark ? "공식 채점 미성공" : "목표 미도달"), value: missed, fill: "color-mix(in oklab, var(--muted-foreground) 55%, transparent)", tone: "bg-muted-foreground/55" },
    { key: "unknown", name: t(benchmark ? "채점 결과 없음" : "목표 결과 없음"), value: unknown, fill: "color-mix(in oklab, var(--muted-foreground) 25%, transparent)", tone: "bg-muted-foreground/25" },
    { key: "pending", name: t("진행 중"), value: pending, fill: "var(--chart-blue)", tone: "bg-chart-blue" },
  ].filter((row) => row.value > 0), [benchmark, benchmarkKind, reached, missed, unknown, pending]);
  const total = rows.reduce((sum, row) => sum + row.value, 0);
  const config: ChartConfig = Object.fromEntries(rows.map((row) => [row.key, { label: row.name, color: row.fill }]));

  return (
    <Panel title={t("결과 분포")} className="lg:col-span-4">
      {runs.length === 0 ? (
        <NoRuns tall title={t("끝난 Run이 없습니다")} description={t("팬테스팅을 실행하면 결과 분포가 여기에 쌓입니다.")} onStart={onStart} />
      ) : (
        <div className="flex h-[360px] items-center gap-4">
          <ChartContainer config={config} aria-hidden className="aspect-square size-36 shrink-0">
            <PieChart accessibilityLayer={false}>
              <Pie data={rows} dataKey="value" nameKey="name" innerRadius={44} outerRadius={64} strokeWidth={2} paddingAngle={1} rootTabIndex={-1}>
                <Label content={({ viewBox }) => {
                  if (!viewBox || !("cx" in viewBox)) return null;
                  const cx = viewBox.cx ?? 0;
                  const cy = viewBox.cy ?? 0;
                  return (
                    <text x={cx} y={cy} textAnchor="middle" dominantBaseline="middle">
                      <tspan x={cx} y={cy - 6} className="fill-foreground text-2xl font-medium tabular-nums">{runs.length}</tspan>
                      <tspan x={cx} y={cy + 16} className="fill-muted-foreground text-xs">{t("전체 Run")}</tspan>
                    </text>
                  );
                }} />
              </Pie>
            </PieChart>
          </ChartContainer>
          <ul className="m-0 flex min-w-0 flex-1 list-none flex-col gap-3 p-0">
            {rows.map((row) => (
              <li key={row.key} className="flex flex-col gap-1">
                <span className="flex items-center gap-2 text-xs">
                  <i className={`size-2 shrink-0 rounded-full ${row.tone}`} aria-hidden />
                  <span className="min-w-0 flex-1 truncate text-muted-foreground">{row.name}</span>
                  <b className="text-sm font-medium tabular-nums">{row.value}</b>
                  <span className="w-10 text-right tabular-nums text-muted-foreground">{Math.round((row.value / total) * 100)}%</span>
                </span>
                <ShareBar share={row.value / total} tone={row.tone} />
              </li>
            ))}
          </ul>
        </div>
      )}
    </Panel>
  );
}
