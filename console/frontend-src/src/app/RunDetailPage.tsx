import { useEffect, useState } from "react";
import { ChevronRight } from "@/components/ui/icons";
import { api } from "../api/client";
import { t } from "../i18n";
import { environmentScope, useEnvironment } from "./environment";
import { ControlTags } from "../components/controls/ControlTags";
import { useControls } from "../components/controls/useControls";
import { RunDetail } from "../components/run-detail/RunDetail";
import { ScenarioSummary, ScenarioSummarySkeleton } from "../components/scenario-summary/ScenarioSummary";
import { AssessmentScenarioSummary } from "../components/scenario-summary/AssessmentScenarioSummary";
import { ScenarioDefinition } from "../components/scenario-summary/ScenarioDefinition";
import { Button } from "../components/ui/button";
import type { RunOverlay } from "../components/run/types";
import type { PressureBasis } from "../constants/pressure";
import type { Route } from "./routes";
import type { PressureSummary, Run } from "./types";

/** Either one run's detail (runId) or a scenario's analysis across its runs (scenarioId). */
export function RunDetailPage({
  availableRuns,
  historyLoaded,
  selectedRun,
  scenarioId,
  runId,
  pressureBasis,
  view,
  navigate,
}: {
  availableRuns: Run[];
  historyLoaded: boolean;
  selectedRun?: Run;
  scenarioId?: string;
  runId?: string;
  pressureBasis?: PressureBasis;
  view?: "scenario" | "pressure" | "outcome";
  navigate: (r: Route) => void;
}) {
  const runScope = environmentScope(useEnvironment().environment);
  const [runs, setRuns] = useState<Run[]>([]);
  const [overlays, setOverlays] = useState<Record<string, RunOverlay | undefined>>({});
  const [pressure, setPressure] = useState<PressureSummary>();
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState("");
  useEffect(() => {
    setOverlays({});
    if (!scenarioId && !runId) {
      if (!historyLoaded) {
        setLoading(true);
        return;
      }
      setRuns(availableRuns);
      setLoadError("");
      setLoading(false);
      return;
    }
    if (runId && selectedRun?.run_id === runId) {
      setRuns([selectedRun]);
      setLoading(false);
      return;
    }
    if (pressureBasis || (!scenarioId && !runId && view === "pressure")) {
      setRuns([]);
      setLoading(false);
      return;
    }
    // Preserve the global history while a scoped refresh happens. This keeps
    // Scenario overview responsive when navigating back and forth between tabs.
    const cached = scenarioId
      ? availableRuns.filter((item) => item.scenario === scenarioId)
      : availableRuns;
    setRuns(cached);
    setLoading(!historyLoaded && cached.length === 0);
    setLoadError("");
    let timeoutId: ReturnType<typeof setTimeout> | undefined;
    // Large benchmark folders can contain hundreds of run summaries. Give
    // the first uncached history scan enough time to complete; subsequent
    // refreshes are served from the backend summary cache.
    const timeout = new Promise<never>((_, reject) => { timeoutId = setTimeout(() => reject(new Error("Run history took too long to load.")), 30000); });
    // Race the request itself so a slow response rejects once and is handled.
    Promise.race([api.getRuns(scenarioId, runScope) as Promise<Run[]>, timeout])
      .then((next: Run[]) => {
        const scoped = scenarioId ? next.filter((item) => item.scenario === scenarioId) : next;
        setRuns(scoped);
        if (scenarioId && view === "outcome") {
          scoped.forEach((r) =>
            api
              .getOverlay(r.run_id)
              .then((overlay: RunOverlay) =>
                setOverlays((o) => ({ ...o, [r.run_id]: overlay })),
              )
              .catch(() => undefined),
          );
        }
      })
      .catch((error) => {
        // Cached rows remain useful if the background refresh fails.
        setLoadError(error instanceof Error ? error.message : "Could not load run history.");
      })
      .finally(() => { clearTimeout(timeoutId); setLoading(false); });
  }, [availableRuns, historyLoaded, scenarioId, runId, pressureBasis, view, selectedRun, runScope]);
  useEffect(() => {
    if (!scenarioId || view !== "outcome") {
      setPressure(undefined);
      return;
    }
    let polls = 0;
    const load = () => {
      polls += 1;
      api.getPressure(scenarioId).then((next) => {
        setPressure(next);
        // 압력 실험이 완료되면 폴링 중단 (무한 3s 폴링 방지).
        const done = (next as { status?: string })?.status === "completed";
        if ((done || polls >= 20) && timer !== undefined) {
          window.clearInterval(timer);
        }
      }).catch(() => setPressure(undefined));
    };
    load();
    const timer = setInterval(load, 3000);
    return () => clearInterval(timer);
  }, [scenarioId, view]);
  // A run has its own page; the scenario analysis never embeds one.
  const openRun = (run: Run) => navigate({ page: "detail", runId: run.run_id, view: "scenario" });
  const model = runs.find((r) => r.model)?.model;
  const controlCatalog = useControls();
  const detailRun = runId ? (selectedRun?.run_id === runId ? selectedRun : runs.find((run) => run.run_id === runId)) : undefined;
  return (
    <>
    {scenarioId && !runId && <div className="flex flex-wrap items-center gap-2 border-b border-border bg-background px-4 py-2 text-sm text-muted-foreground md:px-6">
      <button type="button" className="rounded-md border-0 bg-transparent p-0 text-muted-foreground underline-offset-4 shadow-none hover:text-foreground hover:underline" onClick={() => navigate({ page: "scenarios" })}>
        {t("시나리오")}
      </button>
      <ChevronRight className="size-3.5" aria-hidden="true" />
      <strong className="font-medium text-foreground">{scenarioId}</strong>
      <span aria-hidden="true">·</span>
      <span>{model || "—"}</span>
      <span aria-hidden="true">·</span>
      <span>{t("{n}개 Run", { n: runs.length })}</span>
      {(controlCatalog.links[scenarioId]?.length ?? 0) > 0 && (
        <>
          <span aria-hidden="true">·</span>
          <span>{t("검증 항목")}</span>
          <ControlTags ids={controlCatalog.links[scenarioId]} byId={controlCatalog.byId} max={4} />
        </>
      )}
    </div>}
    <main className="run-detail-scroll flex-1 overflow-y-auto" aria-label="Run Detail">
      {scenarioId && !runId && <div className="mx-auto w-full max-w-[1400px] px-4 pt-4 md:px-6 md:pt-6"><ScenarioDefinition scenarioId={scenarioId} /></div>}
      {loadError && <p role="alert" className="mx-auto w-full max-w-[1400px] px-4 text-sm text-destructive md:px-6">{loadError}</p>}
      {runId ? (
        detailRun ? <RunDetail run={detailRun} onOpenScenario={(id) => navigate({ page: "detail", scenarioId: id })} /> : <p className="empty">Run not found.</p>
      ) : loading && !runs.length ? (
        <div className="mx-auto w-full max-w-[1400px] p-4 md:p-6"><ScenarioSummarySkeleton /></div>
      ) : (
        <div className="mx-auto w-full max-w-[1400px] p-4 md:p-6">{view === "outcome" ? <><div className="mb-4 flex items-center justify-between"><h2 className="m-0 text-base font-semibold">{t("실험·비교 지표")}</h2><Button type="button" variant="outline" size="sm" onClick={() => navigate({ page: "detail", scenarioId })}>{t("평가 결과로 돌아가기")}</Button></div><ScenarioSummary runs={runs} overlays={overlays} pressure={pressure} onOpenRun={(run) => openRun(run as Run)} /></> : <AssessmentScenarioSummary runs={runs} onOpenRun={(run) => navigate({ page: "analysis", runId: run.run_id, view: "overview" })} onOpenExperiment={() => navigate({ page: "detail", scenarioId, view: "outcome" })} />}</div>
      )}
    </main>
    </>
  );
}
