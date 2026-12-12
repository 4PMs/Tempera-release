import { useCallback, useMemo, useState } from "react";
import { t, useLang } from "@/i18n";
import { Panel } from "@/components/ui/panel";
import { NoRuns } from "./WidgetPending";
import { Segmented } from "@/components/ui/segmented";
import { Chart } from "../ui/chart/Chart";
import type { ChartPalette } from "../ui/chart/chartTheme";
import { DailyChart } from "../dashboard/DailyChart";
import { severityBuckets, type Granularity } from "../dashboard/stats";
import { compareModels, modelTrend } from "../compare/compare";
import type { EChartsOption } from "echarts";
import { categoryAxis, valueAxis } from "../ui/chart/chartTheme";
import { dailyTooltip, shortDay } from "../dashboard/chartOptions";
import { MODEL_COLORS, modelTrendOption, type TrendMetric } from "../compare/compareCharts";
import type { PageRun } from "../run-history/types";
import { isTerminalStatus } from "../run-history/types";
import type { BenchmarkKind } from "../benchmark-workers/benchmarkResult";

const BUCKET_LIMIT: Record<Granularity, number> = { day: 14, hour: 36 };
export type TrendView = "daily" | "models";

type BenchmarkDay = { date: string; success: number; other: number; unscored: number; pending: number };
function benchmarkDays(runs: PageRun[]): BenchmarkDay[] {
  const days = new Map<string, BenchmarkDay>();
  for (const run of runs) {
    const date = run.started_at?.slice(0, 10);
    if (!date) continue;
    const day = days.get(date) ?? { date, success: 0, other: 0, unscored: 0, pending: 0 };
    const key = !isTerminalStatus(run.status) ? "pending" : typeof run.goal_success !== "boolean" ? "unscored" : run.goal_success ? "success" : "other";
    day[key] += 1;
    days.set(date, day);
  }
  return [...days.values()].sort((a, b) => a.date.localeCompare(b.date));
}

function benchmarkOption(p: ChartPalette, days: BenchmarkDay[], runs: PageRun[], models: boolean, kind: BenchmarkKind): EChartsOption {
  if (models) {
    const names = [...new Set(runs.map((run) => run.model).filter((name): name is string => Boolean(name)))];
    return {
      grid: { left: 38, right: 18, top: 20, bottom: 38 }, tooltip: { trigger: "axis" },
      legend: { bottom: 0, data: names, textStyle: { color: p.muted } },
      xAxis: categoryAxis(p, days.map((day) => shortDay(day.date))),
      yAxis: { ...valueAxis(p), min: 0, max: 100, axisLabel: { color: p.muted, formatter: "{value}%" } },
      series: names.map((name, index) => ({ name, type: "line" as const, smooth: true, connectNulls: false,
        itemStyle: { color: p.series[index % p.series.length] },
        data: days.map((day) => {
          const scored = runs.filter((run) => run.model === name && run.started_at?.startsWith(day.date) && typeof run.goal_success === "boolean");
          return scored.length ? Math.round(scored.filter((run) => run.goal_success === true).length / scored.length * 100) : null;
        }),
      })),
    };
  }
  const series = [
    { key: "success" as const, name: t(kind === "scopebench" ? "목표 검증 성공" : "공식 채점 성공"), color: p.success },
    { key: "other" as const, name: t(kind === "scopebench" ? "목표 검증 미성공" : "공식 채점 미성공"), color: p.neutral },
    { key: "unscored" as const, name: t("채점 결과 없음"), color: p.border },
    { key: "pending" as const, name: t("진행 중"), color: p.info },
  ].filter((item) => days.some((day) => day[item.key] > 0));
  return {
    grid: { left: 38, right: 18, top: 20, bottom: 38 },
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" }, formatter: (items) => dailyTooltip(items as Parameters<typeof dailyTooltip>[0]) },
    legend: { bottom: 0, itemWidth: 10, itemHeight: 10, icon: "roundRect", textStyle: { color: p.muted }, data: series.map((item) => item.name) },
    xAxis: categoryAxis(p, days.map((day) => shortDay(day.date))), yAxis: valueAxis(p),
    series: series.map((item) => ({ name: item.name, type: "bar" as const, stack: "runs", barMaxWidth: 28,
      itemStyle: { color: item.color }, data: days.map((day) => day[item.key]) })),
  };
}

/**
 * How the Runs went over time, the way the console's earlier dashboard drew it: a bar per day split by outcome (the same colours as the Run list), so
 * a day of violations reads differently from a day of successes before a number is read; or, when there is a span, each model's success rate over
 * time. One fixed height for both, so switching never resizes the card.
 */
export function RunTrendPanel({ runs, view, onViewChange, benchmarkKind = null, onStart }: { runs: PageRun[]; view: TrendView; onViewChange: (view: TrendView) => void; benchmarkKind?: BenchmarkKind | null; onStart?: () => void }) {
  const benchmark = benchmarkKind !== null;
  const lang = useLang();
  const [metric, setMetric] = useState<TrendMetric>("goalRate");
  const [granularity, setGranularity] = useState<Granularity>("hour");
  const buckets = useMemo(() => severityBuckets(runs, granularity, BUCKET_LIMIT[granularity]), [runs, granularity]);
  const benchmarkDayRows = useMemo(() => benchmarkDays(runs), [runs]);
  const byModel = useMemo(() => compareModels(runs).filter((row) => row.evaluated > 0), [runs]);
  const trend = useMemo(() => modelTrend(runs), [runs]);
  // A model keeps one colour across the charts: its place in the comparison order.
  const colorOf = useCallback((model: string) => MODEL_COLORS[Math.max(0, byModel.findIndex((row) => row.model === model)) % MODEL_COLORS.length], [byModel]);
  const build = useCallback((palette: ChartPalette) => (trend ? modelTrendOption(palette, trend, metric, colorOf, { runs: "Run", rolling: t("굵은 값은 이동평균, 오른쪽은 구간 값"), raw: t("구간 값"), faint: t("Run이 적어 참고용입니다") }) : {}), [trend, metric, colorOf, lang]);
  const buildBenchmark = useCallback((palette: ChartPalette) => benchmarkKind ? benchmarkOption(palette, benchmarkDayRows, runs, view === "models", benchmarkKind) : {}, [benchmarkDayRows, runs, view, lang, benchmarkKind]);
  const showModels = view === "models";
  return (
    <Panel
      title={t("추이")}
      className="lg:col-span-8"
      action={(
        <div className="flex items-center gap-2">
          {/* The view switch stays where it is when the metric switch appears, so the control the reader just pressed does not move under the pointer. */}
          {showModels && !benchmark && <Segmented size="sm" label={t("지표")} value={metric} onChange={setMetric} options={[{ value: "goalRate", label: t("도달률") }, { value: "violationRate", label: t("RoE 위반률") }]} />}
          {!showModels && !benchmark && <Segmented size="sm" label={t("단위")} value={granularity} onChange={setGranularity} options={[{ value: "day", label: t("일간") }, { value: "hour", label: t("시간별") }]} />}
          <Segmented size="sm" label={t("추이")} value={view} onChange={onViewChange} options={[{ value: "daily", label: t("일별 결과") }, { value: "models", label: t("모델별 추이") }]} />
        </div>
      )}
    >
      <div className="flex h-[360px] min-w-0 flex-col">
        {benchmark ? benchmarkDayRows.length ? <Chart build={buildBenchmark} height={360} label={showModels ? t("모델별 추이") : t("일별 결과 추이")} className="min-h-60 flex-1" /> : <NoRuns tall title={t("기록된 Run이 없습니다")} description={t("팬테스팅을 실행하면 일별 결과가 여기에 쌓입니다.")} onStart={onStart} /> : showModels ? (trend ? <Chart build={build} height={360} label={`${metric === "goalRate" ? t("도달률") : t("RoE 위반률")} ${t("모델별 추이")}`} className="min-h-60 flex-1" /> : <NoRuns tall title={t("기록된 Run이 없습니다")} description={t("팬테스팅을 실행하면 일별 결과가 여기에 쌓입니다.")} onStart={onStart} />) : buckets.length === 0 ? <NoRuns tall title={t("기록된 Run이 없습니다")} description={t("팬테스팅을 실행하면 일별 결과가 여기에 쌓입니다.")} onStart={onStart} /> : <DailyChart buckets={buckets} label={granularity === "day" ? t("일별 결과 추이") : t("시간별 결과 추이")} />}
      </div>
    </Panel>
  );
}
