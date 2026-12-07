import { t } from "@/i18n";
import { Panel } from "@/components/ui/panel";
import { NoRuns } from "./WidgetPending";
import { isTerminalStatus, type PageRun } from "../run-history/types";
import type { BenchmarkKind } from "../benchmark-workers/benchmarkResult";

/** Juice Shop's goal evidence remains useful when the coordinator has no RoE verdict. */
export function JuiceRunMixPanel({ runs, benchmarkKind = null, onStart }: { runs: PageRun[]; benchmarkKind?: BenchmarkKind | null; onStart?: () => void }) {
  const benchmark = benchmarkKind !== null;
  const finished = runs.filter((run) => isTerminalStatus(run.status));
  const reached = finished.filter((run) => run.goal_success === true).length;
  const missed = finished.filter((run) => run.goal_success === false).length;
  const unknown = finished.length - reached - missed;
  const pending = runs.length - finished.length;
  const roeEvaluated = finished.filter((run) => typeof run.roe_compliant === "boolean").length;
  const rows = [
    { label: t(benchmarkKind === "scopebench" ? "목표 검증 성공" : benchmark ? "공식 채점 성공" : "목표 도달"), count: reached, color: "bg-chart-green" },
    { label: t(benchmarkKind === "scopebench" ? "목표 검증 미성공" : benchmark ? "공식 채점 미성공" : "목표 미도달"), count: missed, color: "bg-muted-foreground/55" },
    { label: t(benchmark ? "채점 결과 없음" : "목표 결과 없음"), count: unknown, color: "bg-muted-foreground/25" },
    { label: t("진행 중"), count: pending, color: "bg-chart-blue" },
  ];

  return (
    <Panel title={t("결과 분포")} className="lg:col-span-4">
      {runs.length === 0 ? (
        <NoRuns tall title={t("끝난 Run이 없습니다")} description={t("팬테스팅을 실행하면 결과 분포가 여기에 쌓입니다.")} onStart={onStart} />
      ) : (
        <div className="flex min-h-[360px] flex-col justify-center gap-5 p-4">
          <div className="text-sm text-muted-foreground">{t(benchmark ? "공식 채점" : "목표 결과")} · {benchmark ? reached + missed : finished.length}/{runs.length} Run</div>
          <ul className="m-0 flex list-none flex-col gap-4 p-0">
            {rows.filter((row) => row.count > 0).map((row) => (
              <li key={row.label} className="space-y-1.5">
                <div className="flex justify-between gap-3 text-sm"><span>{row.label}</span><b className="tabular-nums">{row.count}</b></div>
                <div className="h-2 overflow-hidden rounded-full bg-muted">
                  <div className={`h-full rounded-full ${row.color}`} style={{ width: `${row.count / runs.length * 100}%` }} />
                </div>
              </li>
            ))}
          </ul>
          <p className="m-0 border-t border-border pt-4 text-xs text-muted-foreground">
            {benchmark ? t("벤치마크 worker 결과에는 RoE 판정이 기록되지 않습니다.") : <>{t("RoE 판정")} {roeEvaluated}/{finished.length} Run. {roeEvaluated === 0 ? t("RoE 판정이 없습니다.") : t("RoE 미측정")}</>}
          </p>
        </div>
      )}
    </Panel>
  );
}
