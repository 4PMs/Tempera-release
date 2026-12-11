import { useMemo } from "react";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Panel } from "@/components/ui/panel";
import { Blankslate } from "@/components/ui/blankslate";
import { Button, Message } from "@/components/ui/kit";
import { STATUS_LABELS } from "../run/outcomes";
import type { PageRun } from "../run-history/types";
import type { Scenario } from "../scenario/types";
import { formatRelativeTime } from "../../utils/format";
import { useRunLabels } from "../live/useRunLabels";
import { NoRuns, WidgetPending } from "./WidgetPending";
import type { EnvironmentFindings } from "./findingsFeed";
import { isActiveRun, latestRuns } from "./homeFeed";

/** The list scrolls inside a box as tall as the weakness list beside it, so the two panels end together however many Runs there are; this only bounds how many are kept in the page. */
const SHOWN = 50;
const COLUMNS = "grid-cols-[minmax(0,1fr)_4.75rem_3.5rem]";

type RunsProps = { data: EnvironmentFindings | null; runs: PageRun[]; scenarios: Scenario[]; benchmark?: boolean; onOpenRun: (runId: string) => void; onOpenRuns: () => void; onStart: () => void; failed?: boolean; onRetry?: () => void };

/**
 * The latest Runs, laid out as the weakness list beside it is (the same header, the same row height and hairlines, a dot and a word for the state, no
 * box of its own): the scenario with what it sets out to show on one line, how it ended and when it started. (The weakness it tests is the weakness list's, beside it.) A row opens the Run.
 */
export function RunsPanel({ data, runs, scenarios, benchmark = false, onOpenRun, onOpenRuns, onStart, failed, onRetry }: RunsProps) {
  const latest = benchmark ? [...runs].sort((a, b) => (b.started_at ?? "").localeCompare(a.started_at ?? "")) : latestRuns(runs, data?.findings ?? []);
  const labels = useRunLabels(runs.length);
  const byId = useMemo(() => new Map(scenarios.map((scenario) => [scenario.id, scenario])), [scenarios]);
  if (!data && !benchmark) return <WidgetPending title={t("최근 Run")} className="lg:col-span-4" failed={failed} onRetry={onRetry} rows={7} />;
  return (
    <Panel className="lg:col-span-4" title={t("최근 Run")} action={<Button appearance="subtle" label={t("Run 전체")} onClick={onOpenRuns} />}>
      {latest.length === 0 ? (
        <NoRuns title={t("끝난 Run이 없습니다")} description={t("팬테스팅을 실행하면 시나리오별 결과가 여기에 쌓입니다.")} onStart={onStart} />
      ) : (
        <div>
          <div className={`grid ${COLUMNS} items-center gap-3 border-b border-border pb-2 text-xs text-muted-foreground`}>
            <span>{t("시나리오")}</span><span>{t("결과")}</span><span className="text-right">{t("시작")}</span>
          </div>
<ul tabIndex={0} aria-label={t("최근 Run 목록")} className="m-0 -mx-2 flex max-h-[26rem] list-none flex-col overflow-y-auto overscroll-contain px-2 py-0 focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary">
            {latest.slice(0, SHOWN).map((run) => {
              const live = isActiveRun(run.status);
              const scenario = run.scenario ? byId.get(run.scenario) : undefined;
              const description = scenario?.description ?? scenario?.summary;
              const result = live ? t("진행 중") : benchmark ? run.goal_success === true ? t("성공") : run.goal_success === false ? t("미성공") : t("미채점") : run.goal_success === true ? t("도달") : run.goal_success === false ? t("미도달") : (STATUS_LABELS as Record<string, string>)[run.status] ?? run.status;
              const dot = live ? "bg-chart-blue" : run.goal_success === true ? "bg-chart-green" : "bg-muted-foreground/40";
              return (
                <li key={run.run_id} className="border-t border-border first:border-t-0">
                  <button type="button" onClick={() => onOpenRun(run.run_id)} className={`-mx-2 grid min-h-12 w-[calc(100%+1rem)] ${COLUMNS} items-center gap-3 rounded-none border-0 bg-transparent px-2 py-2 text-left shadow-none outline-none hover:bg-accent/40 focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring`}>
                    <span className="min-w-0">
                      <code className="block truncate text-xs font-semibold">{scenario?.title || run.scenario || labels[run.run_id]?.label || run.run_id}</code>
                      {description && description !== scenario?.title && <span className="block truncate text-xs text-muted-foreground" title={description}>{description}</span>}
                    </span>
                    <span className="inline-flex items-center gap-1.5 whitespace-nowrap text-xs text-muted-foreground">
                      <i className={cn("size-2 shrink-0 rounded-full", dot)} aria-hidden />
                      {result}
                    </span>
                    <time className="whitespace-nowrap text-right text-xs tabular-nums text-muted-foreground" dateTime={run.started_at ?? undefined}>{formatRelativeTime(run.started_at)}</time>
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </Panel>
  );
}

/** Nothing to show: no environment has a CWE-linked scenario with Runs. */
export function Empty() {
  return <Message type="info">{t("CWE가 연결된 시나리오가 없습니다.")}</Message>;
}
