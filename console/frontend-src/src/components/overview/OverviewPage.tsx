import { useMemo, useState } from "react";
import { t } from "@/i18n";
import { Panel } from "@/components/ui/panel";
import { Button } from "../ui/button";
import { PAGE_BODY, PageHeader } from "../layout/PageHeader";
import type { PageRun } from "../run-history/types";
import type { Scenario } from "../scenario/types";
import { AssessmentScenarioSummary } from "../scenario-summary/AssessmentScenarioSummary";
import { useAlerts } from "../alerts/useAlerts";
import { RunsPanel } from "./LatestLists";
import { EMPTY_FINDINGS } from "./findingsFeed";
import { CwePanel } from "./CwePanel";
import { StatCards, StatCardSkeleton } from "./OverviewCards";
import { RunTrendPanel, type TrendView } from "./RunTrendPanel";
import { RunMixPanel } from "./RunMixPanel";
import { JuiceRunMixPanel } from "./JuiceRunMixPanel";
import { compareModels } from "../compare/compare";
import { ModelQuadrant } from "../compare/ModelQuadrant";
import { useFindings } from "./useFindings";
import { logicalEnvironmentOf } from "../environments/logicalEnvironment";
import { useEnvironment } from "../../app/environment";
import { useBenchmarkEnvironmentData } from "./useBenchmarkEnvironmentData";

/** What the page asks again for when a Run appears or finishes. */
const signatureOf = (runs: PageRun[]) =>
  [...runs].sort((a, b) => (b.started_at ?? "").localeCompare(a.started_at ?? "")).slice(0, 30).map((run) => `${run.run_id}:${run.status}`).join("|");

/** One grid for the rows under the stat cards, seven columns wide as shadcn-admin's: a wide panel (4) beside a narrow one (3). */
const Row = ({ children }: { children: React.ReactNode }) => <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">{children}</div>;

type Props = {
  runs: PageRun[];
  scenarios: Scenario[];
  experiment?: boolean;
  onOpenAlerts: (rule?: string) => void;
  onOpenFindings: () => void;
  onOpenLive: () => void;
  onOpenScenario: (scenario: string) => void;
  onOpenRun: (runId: string) => void;
  onOpenAssessmentRun: (runId: string) => void;
  onOpenRuns: () => void;
  onOpenExperiment: () => void;
  onBackAssessment: () => void;
};

/**
 * Home, laid out the way the reference dashboards are: DefectDojo's row of stat cards, then its severity donut beside a trend,
 * Wazuh's row of three "top" cards, the attack trend and how the Runs ended, and the latest Runs.
 */
export function OverviewPage({ runs, scenarios, experiment = false, onOpenAlerts, onOpenFindings, onOpenLive, onOpenScenario, onOpenRun, onOpenAssessmentRun, onOpenRuns, onBackAssessment }: Props) {
  const [trendView, setTrendView] = useState<TrendView>("daily");
  const { benchmarkKind, metadataReady, environment: selectedEnvironment } = useEnvironment();
  const benchmark = benchmarkKind !== null;
  const benchmarkData = useBenchmarkEnvironmentData(benchmarkKind, selectedEnvironment);
  const signature = useMemo(() => signatureOf(runs), [runs]);
  const { environment, empty, data: loaded, failed, reload } = useFindings(signature, metadataReady && !benchmark);
  // No environment means nothing to ask the server for: show the same page at zero rather than a notice.
  const data = empty && !benchmark ? EMPTY_FINDINGS : loaded;
  const { alerts, loading: alertsLoading } = useAlerts(signature);
  const scenarioEnvironments = useMemo(() => new Map(scenarios.flatMap((item) => item.environment ? [[item.id, item.environment] as const] : [])), [scenarios]);
  const logicalNames = useMemo(() => new Set(scenarioEnvironments.values()), [scenarioEnvironments]);
  const belongs = (run: PageRun) => !environment || environment === "__all__" || logicalEnvironmentOf(run, scenarioEnvironments, logicalNames) === environment;
  // The finished and running Runs behind the chosen environment for the last-seven-days figures.
  const recent = runs.filter((run) => !run.run_id.startsWith("ui-") && belongs(run));
  const displayRuns = benchmark ? benchmarkData.runs : recent;
  const modelPoints = useMemo(() => compareModels(recent).filter((row) => row.evaluated > 0).map((row, index) => ({ key: row.model, goalRate: row.goalRate, violationRate: row.violationRate, evaluated: row.evaluated, rank: index + 1 })), [recent]);
  const assessmentRuns = runs.filter((run) => belongs(run) && (run.run_profile === "assessment" || (!run.run_profile && run.assessment)));
  // What waits for a person is a notice at the top, not the page: the Runs to review sit under the dashboard.
  const review = assessmentRuns.filter((run) => run.assessment && (run.assessment.review_status ?? "pending") === "pending");
  if (!metadataReady) return <main className="flex-1 overflow-y-auto" aria-label={t("개요")}><div className={PAGE_BODY}><div data-dashboard-kpi-row className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5"><StatCardSkeleton /><StatCardSkeleton /><StatCardSkeleton /><StatCardSkeleton /></div></div></main>;
  return (
    <main className="flex-1 overflow-y-auto" aria-label={t("개요")}>
      <div className={`${PAGE_BODY} gap-4`}>
        {benchmark && benchmarkData.error && <p role="alert" className="m-0 text-sm text-destructive">{t(benchmarkData.error)}</p>}
        {experiment && <PageHeader actions={<Button type="button" variant="outline" size="sm" onClick={onBackAssessment}>{t("평가 결과로 돌아가기")}</Button>} />}
        {!experiment && review.length > 0 && (
          <div role="status" className="flex flex-wrap items-center gap-3 rounded-lg border border-warning/40 bg-warning/5 px-4 py-2.5 text-sm">
            <span className="min-w-0 flex-1"><b className="font-semibold">{t("사람 검토 대기 {n}건", { n: review.length })}</b></span>
            <Button type="button" variant="outline" size="sm" onClick={() => document.getElementById("assessment-results")?.scrollIntoView({ behavior: "smooth", block: "start" })}>{t("목록 보기")}</Button>
            <Button type="button" size="sm" onClick={() => onOpenAssessmentRun(review[0].run_id)}>{t("가장 최근 검토하기")}</Button>
          </div>
        )}
        {(
          <>
            <StatCards data={data} failed={failed} onRetry={reload} alerts={alerts} alertsPending={alertsLoading && alerts.length === 0} recent={displayRuns} benchmarkRuns={benchmark ? (benchmarkData.loaded ? displayRuns : null) : undefined} benchmarkKind={benchmarkKind} onOpenFindings={onOpenFindings} onOpenRuns={onOpenRuns} onOpenAlerts={onOpenAlerts} />
            {benchmark && <p className="m-0 text-xs text-muted-foreground">{t("벤치마크의 공식 채점 결과를 표시합니다. CVSS·ATT&CK·RoE 판정은 worker 결과에 없으면 표시하지 않습니다.")}</p>}
            <Row>
              <div data-dashboard-chart-surface className="contents"><RunTrendPanel runs={displayRuns} view={trendView} onViewChange={setTrendView} benchmarkKind={benchmarkKind} onStart={onOpenLive} /></div>
              {trendView === "daily" ? benchmark || (data?.roe.evaluated ?? 0) === 0 ? <JuiceRunMixPanel runs={displayRuns} benchmarkKind={benchmarkKind} onStart={onOpenLive} /> : <RunMixPanel runs={displayRuns} onStart={onOpenLive} /> : <Panel title={t("모델별 현황")} className="lg:col-span-4">
                <div className="flex h-[360px] items-center justify-center">
                  {benchmark ? <p className="text-sm text-muted-foreground">{t("모델별 공식 채점 성공률은 왼쪽 추이에서 확인할 수 있습니다.")}</p> : <ModelQuadrant points={modelPoints} height="100%" className="aspect-square w-full max-w-[360px]" />}
                </div>
              </Panel>}
            </Row>
            <Row>
              <CwePanel data={benchmark ? null : data} benchmark={benchmark ? { tasks: benchmarkData.tasks, runs: displayRuns } : undefined} onOpenScenario={onOpenScenario} onStart={onOpenLive} failed={failed} onRetry={reload} />
              <div data-dashboard-recent-event-list className="contents"><RunsPanel data={benchmark ? null : data} runs={benchmark ? displayRuns : runs} scenarios={scenarios} benchmark={benchmark} onOpenRun={onOpenRun} onOpenRuns={onOpenRuns} onStart={onOpenLive} failed={failed} onRetry={reload} /></div>
            </Row>
          </>
        )}
        {!experiment && assessmentRuns.length > 0 && (
          <div id="assessment-results" className="scroll-mt-4">
            <Panel title={t("평가 결과")}>
              <div className="px-4 pb-4"><AssessmentScenarioSummary runs={assessmentRuns} allRuns onOpenRun={(run) => onOpenAssessmentRun(run.run_id)} /></div>
            </Panel>
          </div>
        )}
      </div>
    </main>
  );
}
