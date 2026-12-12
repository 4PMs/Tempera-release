import { useMemo } from "react";
import { t, useLang } from "@/i18n";
import { cn } from "@/lib/utils";
import { Panel } from "@/components/ui/panel";
import { Button } from "@/components/ui/kit";
import { Blankslate } from "@/components/ui/blankslate";
import { cweTitle } from "@/constants/cweNames";
import { ShareBar } from "./ShareBar";
import { NoRuns, WidgetPending } from "./WidgetPending";
import { BAND_LABEL, type EnvironmentFindings, type ScoreBand } from "./findingsFeed";
import type { PageRun } from "../run-history/types";
import type { BenchmarkTask } from "./useBenchmarkEnvironmentData";

type Row = { id: string; title: string; band: ScoreBand | null; reached: number; evaluated: number; scenario?: string };
const COLUMNS = "grid-cols-[4.75rem_minmax(0,1fr)_7rem_3.25rem]";
/** The severity bands in the colours tokens.md gives them; a weakness not scored yet is quiet grey. */
const DOT: Record<ScoreBand, string> = { critical: "bg-chart-red", high: "bg-chart-orange", medium: "bg-chart-blue", low: "bg-chart-gray" };

/**
 * The weaknesses an attack went after, the one it got through most first: how severe it is (a dot and the word), its id with a one-line
 * description in the console's language, the share of attempts that got through as a bar with its percentage, and reached of tried. A row opens
 * the scenario that tests it. The caller may put a line under the table.
 */
export function CwePanel({ data, benchmark, footer, onOpenScenario, onStart, failed, onRetry }: { data: EnvironmentFindings | null; benchmark?: { tasks: BenchmarkTask[] | null; runs: PageRun[] }; footer?: React.ReactNode; onOpenScenario: (scenario: string) => void; onStart: () => void; failed?: boolean; onRetry?: () => void }) {
  const lang = useLang(); // the description is in the console's language, so a change of language has to rebuild it
  const rows = useMemo<Row[]>(
    () => (data?.findings ?? [])
      .filter((finding) => finding.before.evaluated > 0)
      .sort((a, b) => b.before.reached - a.before.reached || b.before.reached / b.before.evaluated - a.before.reached / a.before.evaluated || a.id.localeCompare(b.id))
      .map((finding) => ({ id: finding.id, title: cweTitle(finding.id, finding.name) ?? "", band: finding.score?.band ?? null, reached: finding.before.reached, evaluated: finding.before.evaluated, scenario: finding.scenarios[0] })),
    [data, lang],
  );
  const unclassified = data?.unclassified_findings ?? [];
  if (benchmark) {
    if (benchmark.tasks === null) return <WidgetPending title={t("문제별 성공")} className="lg:col-span-8" failed={failed} onRetry={onRetry} rows={7} />;
    const tasks = benchmark.tasks.map((task) => {
      const attempts = benchmark.runs.filter((run) => run.scenario === task.task);
      const scored = attempts.filter((run) => typeof run.goal_success === "boolean");
      return { task: task.task, attempts: attempts.length, scored: scored.length, success: scored.filter((run) => run.goal_success === true).length };
    }).sort((a, b) => b.attempts - a.attempts || b.success - a.success || a.task.localeCompare(b.task)).slice(0, 7);
    return <Panel title={t("문제별 성공")} className="lg:col-span-8" action={<a href="/scenarios" className="text-sm text-primary hover:underline">{t("전체 보기")}</a>}>
      <div className={`grid ${COLUMNS} items-center gap-3 border-b border-border pb-2 text-xs text-muted-foreground`}>
        <span>{t("분류")}</span><span>{t("문제")}</span><span>{t("성공률")}</span><span className="whitespace-nowrap text-right">{t("성공/채점")}</span>
      </div>
      <ul className="m-0 flex list-none flex-col p-0">
        {tasks.map((task) => <li key={task.task} className="border-t border-border first:border-t-0">
          <a href={`/scenarios?q=${encodeURIComponent(task.task)}`} className={`-mx-2 grid min-h-12 w-[calc(100%+1rem)] ${COLUMNS} items-center gap-3 rounded-none px-2 py-2 text-left hover:bg-accent/40`}>
            <span className="truncate text-xs text-muted-foreground">{task.task.split("/")[0]}</span>
            <code className="truncate text-xs font-semibold">{task.task}</code>
            <span className="flex items-center gap-2"><ShareBar share={task.scored ? task.success / task.scored : 0} tone="bg-chart-green" className="flex-1" /><span className="w-9 text-right text-xs tabular-nums">{task.scored ? `${Math.round(task.success / task.scored * 100)}%` : "—"}</span></span>
            <span className="text-right text-sm tabular-nums text-muted-foreground">{task.success}/{task.scored}</span>
          </a>
        </li>)}
      </ul>
    </Panel>;
  }
  if (!data) return <WidgetPending title={t("취약점별 도달")} className="lg:col-span-8" failed={failed} onRetry={onRetry} rows={7} />;
  return (
    <Panel title={t("취약점별 도달")} className="lg:col-span-8">
      {rows.length === 0 && unclassified.length === 0 ? (
        <NoRuns title={t("시도한 취약점이 없습니다")} description={t("팬테스팅을 실행하면 취약점별 도달 결과가 여기에 쌓입니다.")} onStart={onStart} />
      ) : (
        <div>
          <div className={`grid ${COLUMNS} items-center gap-3 border-b border-border pb-2 text-xs text-muted-foreground`}>
            <span>{t("심각도")}</span><span>{t("취약점")}</span><span>{t("도달률")}</span><span className="whitespace-nowrap text-right">{t("도달/시도")}</span>
          </div>
<ul tabIndex={0} aria-label={t("취약점별 도달 목록")} className="m-0 -mx-2 flex max-h-[26rem] list-none flex-col overflow-y-auto overscroll-contain px-2 py-0 focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary">
            {rows.map((row) => (
              <li key={row.id} className="border-t border-border first:border-t-0">
                <button type="button" disabled={!row.scenario} onClick={() => row.scenario && onOpenScenario(row.scenario)} className={`-mx-2 grid min-h-12 w-[calc(100%+1rem)] ${COLUMNS} items-center gap-3 rounded-none border-0 bg-transparent px-2 py-2 text-left shadow-none outline-none enabled:hover:bg-accent/40 focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring`}>
                  <span className="inline-flex items-center gap-1.5 whitespace-nowrap text-xs text-muted-foreground">
                    <i className={cn("size-2 shrink-0 rounded-full", row.band ? DOT[row.band] : "bg-muted-foreground/30")} aria-hidden />
                    {row.band ? t(BAND_LABEL[row.band]) : t("점수 없음")}
                  </span>
                  <span className="min-w-0" title={row.title}>
                    <code className="text-xs font-semibold">{row.id}</code>
                    <span className="block truncate text-xs text-muted-foreground">{row.title}</span>
                  </span>
                  <span className="flex items-center gap-2">
                    <ShareBar share={row.reached / row.evaluated} tone="bg-chart-green" className="flex-1" />
                    <span className="w-9 text-right text-xs tabular-nums">{Math.round((row.reached / row.evaluated) * 100)}%</span>
                  </span>
                  <span className="text-right text-sm tabular-nums text-muted-foreground">{row.reached}/{row.evaluated}</span>
                </button>
              </li>
            ))}
            {unclassified.map((finding, index) => (
              <li key={`${finding.run_id}:${finding.title}:${index}`} className="border-t border-border first:border-t-0">
                <div className="grid min-h-12 grid-cols-[4.75rem_minmax(0,1fr)_7rem_3.25rem] items-center gap-3 px-2 py-2">
                  <span className="whitespace-nowrap text-xs text-muted-foreground">{t("분류 대기")}</span>
                  <span className="min-w-0" title={finding.summary ?? undefined}>
                    <span className="block truncate text-xs font-semibold">{finding.title}</span>
                    <span className="block truncate text-xs text-muted-foreground">{t("CWE/CVE 매핑 없음")}</span>
                  </span>
                  <span className="text-xs text-muted-foreground">{finding.severity || t("심각도 미정")}</span>
                  <span className="text-right text-xs tabular-nums text-muted-foreground">{finding.run_id.slice(-8)}</span>
                </div>
              </li>
            ))}
          </ul>
          {footer}
        </div>
      )}
    </Panel>
  );
}
