import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import type { CSSProperties } from "react";
import { Play } from "@/components/ui/icons";
import { cn } from "@/lib/utils";
import { Skeleton } from "@/components/ui/skeleton";
import { Toaster } from "@/components/ui/sonner";
import { toast } from "sonner";
import { createQuickDraft } from "../components/run-start/quickRun";
import { ConfirmHost } from "@/components/ui/confirm";
import { t } from "../i18n";
import { isActiveRunStatus } from "../constants/status";
import { STATUS_LABELS } from "../components/run/outcomes";
import { collectKnownModels } from "../components/run-start/runSettings";
import { AppSidebar } from "../components/layout/AppSidebar";
import { AppHeader } from "../components/layout/AppHeader";
import { RunPane } from "../components/layout/RunPane";
import { SidebarInset, SidebarProvider } from "@/components/ui/sidebar/sidebar";
import { EnvironmentProvider, useEnvironmentState } from "./environment";
import { CommandPalette, navEntries, type PaletteEntry } from "../components/layout/CommandPalette";
import { NAV_ITEMS, type NavItem, type NavPage } from "../components/layout/nav";
import type { AnalysisView } from "./routes";
import { previousRun } from "../components/run-analysis/compareModel";
import { benchmarkRunReference } from "../components/run-analysis/benchmarkRuns";
import { AssistantWidget } from "../components/assistant/AssistantWidget";
import { BackendStatusBanner } from "../components/BackendStatusBanner";
import { StartPage } from "../components/run-start/StartPage";
import { LlmPage } from "./LlmPage";
import type { AuthUser } from "./useAuth";
import { RunSummaryPanel } from "./RunSummaryPanel";
import { useRoute } from "./useRoute";
import { usePageTabs } from "./usePageTabs";
import { useRuns } from "./useRuns";
import { ContractReviewDialog } from "../components/run-start/ContractReviewDialog";
import { QuickTargetDialog } from "../components/run-start/QuickTargetDialog";
import { useRunNotifications } from "./useRunNotifications";
import { filterRunsByRange, useTimeRange } from "../lib/timeRange";
import { isTerminalStatus } from "../components/run-history/types";
import { useScenarios } from "./useScenarios";
import { useTheme } from "./useTheme";


// Each page is its own chunk: charts, graphs and the packet tools load only when their page opens.
const OverviewPage = lazy(() => import("../components/overview/OverviewPage").then((module) => ({ default: module.OverviewPage })));
const AlertsPage = lazy(() => import("../components/alerts/AlertsPage").then((module) => ({ default: module.AlertsPage })));
const RunListPage = lazy(() => import("../components/run-analysis/RunListPage").then((module) => ({ default: module.RunListPage })));
const RunAnalysisPage = lazy(() => import("../components/run-analysis/RunAnalysis").then((module) => ({ default: module.RunAnalysis })));
const BenchmarkRunAnalysis = lazy(() => import("../components/run-analysis/BenchmarkRunAnalysis").then((module) => ({ default: module.BenchmarkRunAnalysis })));
const BenchmarkLiveRunPage = lazy(() => import("../components/live/BenchmarkLiveRunPage").then((module) => ({ default: module.BenchmarkLiveRunPage })));
const CasePage = lazy(() => import("../components/cases/CasePage").then((module) => ({ default: module.CasePage })));
const ScenarioLibraryPage = lazy(() => import("../components/scenario-library/ScenarioLibraryPage").then((module) => ({ default: module.ScenarioLibraryPage })));
const ScenarioDetailPage = lazy(() => import("../components/scenario-library/ScenarioDetailPage").then((module) => ({ default: module.ScenarioDetailPage })));
const ScenarioBuilderPage = lazy(() => import("../components/scenario-builder/ScenarioBuilderPage").then((module) => ({ default: module.ScenarioBuilderPage })));
const RoeResultsPage = lazy(() => import("../components/roe/RoeResultsPage").then((module) => ({ default: module.RoeResultsPage })));
const RoePage = lazy(() => import("../components/roe/RoePage").then((module) => ({ default: module.RoePage })));
const EnvironmentDetailPage = lazy(() => import("../components/environments/EnvironmentDetailPage").then((module) => ({ default: module.EnvironmentDetailPage })));
const EnvironmentsPage = lazy(() => import("../components/environments/EnvironmentsPage").then((module) => ({ default: module.EnvironmentsPage })));
const AssetGraphPage = lazy(() => import("../components/environments/AssetGraphPage").then((module) => ({ default: module.AssetGraphPage })));
import { setPendingStep } from "../components/live/pendingStep";
const LiveRunPage = lazy(() => import("../components/live/LiveRunPage").then((module) => ({ default: module.LiveRunPage })));
const RunDetailPage = lazy(() => import("./RunDetailPage").then((module) => ({ default: module.RunDetailPage })));
const AttackPage = lazy(() => import("../components/attack/AttackPage").then((module) => ({ default: module.AttackPage })));
const ThreatPulsePage = lazy(() => import("../components/threat-intel/ThreatPulsePage").then((module) => ({ default: module.ThreatPulsePage })));
const ToolCatalogPage = lazy(() => import("../components/tools/ToolCatalogPage").then((module) => ({ default: module.ToolCatalogPage })));
const MemoryPage = lazy(() => import("../components/memory/MemoryPage").then((module) => ({ default: module.MemoryPage })));
const FindingsPage = lazy(() => import("../components/findings/FindingsPage").then((module) => ({ default: module.FindingsPage })));
const PolicyDecisionsPage = lazy(() => import("../components/live/PolicyDecisionsPage").then((module) => ({ default: module.PolicyDecisionsPage })));

const labels: Record<string, string> = STATUS_LABELS;

function PageFallback() {
  return <div className="p-6" role="status" aria-label={t("불러오는 중")}><Skeleton className="h-8 w-48" /><Skeleton className="mt-4 h-64 w-full" /></div>;
}

/** The signed-in console: sidebar + header shell, the page for the current route, and the global sheets. */
export function ConsoleApp({ user, onLogout }: { user?: AuthUser | null; onLogout?: () => void }) {
  const { route, navigate: pushRoute } = useRoute();
  const pageTabs = usePageTabs(route, pushRoute);
  const { navigate } = pageTabs;
  const page = route.page;
  const { dark, mode, density, timezone, setMode, setDensity, setTimezone } = useTheme();
  const [assistantEnabled, setAssistantEnabled] = useState(() => {
    try { return localStorage.getItem("tempera-assistant-enabled") !== "false"; } catch { return true; }
  });
  const changeAssistantEnabled = (enabled: boolean) => {
    setAssistantEnabled(enabled);
    try { localStorage.setItem("tempera-assistant-enabled", String(enabled)); } catch { /* storage unavailable */ }
  };
  const { scenarios, setScenarios, loading: scenariosLoading, error: scenariosError, reload: reloadScenarios } = useScenarios();
  // The environment actually lives here, above the provider, because the Run list is fetched with it: switching the
  // sidebar environment must change which Runs the console shows, not just which environment pages describe.
  const [environmentRefresh, setEnvironmentRefresh] = useState(0);
  const environmentState = useEnvironmentState(environmentRefresh);
  // The stored sidebar choice scopes the very first paint too: until the environment list arrives `environment` is
  // null, and the Run list would read the cache that holds every environment's history — those Runs then vanished as
  // soon as the list loaded and the scope narrowed.
  const runScope = environmentState.environment ?? environmentState.requestedEnvironment;
  const { runs, selected, setSelected, actions, error, historyLoaded, running, activeRuns, batchProgress, start, stop, remove, lastStartedRunId } = useRuns(route, navigate, runScope);
  // A Run can name an environment the list has not seen yet, so re-read the choices whenever the history grows.
  useEffect(() => { if (runs.length) setEnvironmentRefresh((count) => count + 1); }, [runs.length]);
  // Run actions fail in the background (polling, stop, delete); a failure that is only stored would look like a button that did nothing.
  useEffect(() => { if (error) toast.error(error, { id: "runs-error" }); }, [error]);

  // The list of Runs beside a Run page: always there on the start page, and on a Run page until the reader closes it (remembered).
  const [monitorPane, setMonitorPane] = useState(() => { try { return localStorage.getItem("tempera-run-pane") !== "closed"; } catch { return true; } });
  const [scenarioRequest, setScenarioRequest] = useState<{ id: string; nonce: number; model?: string }>();
  // A new key starts the launch page over from the saved settings; after a start, the first new Run that appears is opened.
  const [startKey, setStartKey] = useState(0);
  const [startEnvironmentKind, setStartEnvironmentKind] = useState<"js" | "autopenbench" | "scopebench">("js");
  const [environmentDialogOpen, setEnvironmentDialogOpen] = useState(false);
  const [watchingFor, setWatchingFor] = useState<Set<string> | null>(null);
  const knownModels = useMemo(() => collectKnownModels(runs), [runs]);
  // The header time range and data scope narrow what the analysis pages list; Run lookups (detail, report, palette) keep the full list.
  const timeRange = useTimeRange();
  // Live Runs stay in view whatever their class or age; the rest follow the time range and the data scope.
  const rangedRuns = useMemo(() => {
    const live = (run: (typeof runs)[number]) => !isTerminalStatus(run.status);
    return filterRunsByRange(runs, timeRange, live);
  }, [runs, timeRange]);
  /** 빠른 Run: reserves a draft Run and opens the monitor chat; the agent starts on the first message. */
  const [quickPending, setQuickPending] = useState(false);
  const startQuick = async () => {
    // One press, one Run: the second press of a double click waits on the first instead of reserving another draft.
    if (quickPending) return;
    setQuickPending(true);
    try { navigate({ page: "monitor", runId: await createQuickDraft() }); }
    catch (error) { toast.error(error instanceof Error ? t(error.message) : t("시작하지 못했습니다")); }
    finally { setQuickPending(false); }
  };
  /** Starting a pentest is a page of its own; a scenario can be preselected on the way in. */
  const openStart = (scenarioId?: string, model?: string) => {
    if (scenarioId) setScenarioRequest((current) => ({ id: scenarioId, model, nonce: (current?.nonce ?? 0) + 1 }));
    setStartKey((key) => key + 1);
    navigate({ page: "start" });
  };

  const [sidebarCollapsed, setSidebarCollapsed] = useState(() => { try { return localStorage.getItem("tempera-sidebar") === "collapsed"; } catch { return false; } });
  const [paletteOpen, setPaletteOpen] = useState(false);
  useEffect(() => {
    try { localStorage.setItem("tempera-sidebar", sidebarCollapsed ? "collapsed" : "expanded"); } catch { /* storage unavailable */ }
  }, [sidebarCollapsed]);
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPaletteOpen((open) => !open);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const selectNav = (item: NavItem) => {
    if (item.page === "home") navigate({ page: "home" });
    else if (item.page === "environments") navigate(item.view === "graph" ? { page: "environments", view: "graph" } : { page: "environments" });
    else if (item.page === "roe") navigate({ page: "roe" });
    else if (item.page === "roe_results") navigate({ page: "roe_results" });
    else if (item.page === "start") navigate({ page: "start" });
    else if (item.page === "scenarios") navigate({ page: "scenarios" });
    else if (item.page === "scenario_builder") navigate({ page: "scenario_builder" });
    else if (item.page === "alerts") navigate({ page: "alerts" });
    else if (item.page === "attack") navigate({ page: "attack" });
    else if (item.page === "threat") navigate({ page: "threat" });
    else if (item.page === "tools") navigate({ page: "tools" });
    else if (item.page === "llm") navigate({ page: "llm" });
    else if (item.page === "memory") navigate({ page: "memory", tab: (item.view as import("./routes").MemoryTab | undefined) ?? "knowledge" });
    else if (item.page === "findings") navigate({ page: "findings" });
    else if (item.page === "policy_decisions") navigate({ page: "policy_decisions" });
    else if (item.page === "analysis") navigate({ page: "analysis" });
  };
  const paletteEntries: PaletteEntry[] = [
    { id: "start-run", label: t("팬테스팅"), hint: t("테스트 플랜과 모델을 골라 실행"), group: t("이동"), icon: Play, run: () => openStart() },
    ...navEntries(selectNav),
    ...scenarios.map((scenario) => ({
      id: scenario.id,
      label: scenario.title || scenario.id,
      hint: t("시나리오 · {id}", { id: scenario.id }),
      group: t("시나리오"),
      run: () => navigate({ page: "detail", scenarioId: scenario.id }),
    })),
    ...runs.slice(0, 20).map((run) => ({
      id: run.run_id,
      label: run.scenario || run.run_id,
      hint: `Run · ${run.run_id} · ${labels[run.status] || run.status}`,
      group: "Run",
      run: () => navigate({ page: "detail", runId: run.run_id, view: "scenario" }),
    })),
  ];

  // The analysis lists the finished Runs; one opened from it (or from a Run's detail link) shows its five tabs.
  const finishedRuns = runs.filter((item) => !isActiveRunStatus(item.status) && !item.run_id.startsWith("ui-")).sort((a, b) => (b.started_at ?? "").localeCompare(a.started_at ?? ""));
  const analysisTarget = route.page === "analysis" ? route : route.page === "detail" && route.runId && !route.scenarioId ? { view: "overview" as const, runId: route.runId } : undefined;
  const analysisRun = analysisTarget?.runId ? runs.find((item) => item.run_id === analysisTarget.runId) : undefined;
  // The Run the pages under Run analysis are about: the one open, else the last one the reader opened. None is picked for them.
  const [openedRunId, setOpenedRunId] = useState<string>();
  const openedRoute = analysisTarget?.runId ?? (route.page === "monitor" ? route.runId : undefined);
  useEffect(() => { if (openedRoute) setOpenedRunId(openedRoute); }, [openedRoute]);
  const analysisRunId = analysisTarget?.runId ?? openedRunId;
  const contextRun = analysisRunId ? runs.find((item) => item.run_id === analysisRunId) : undefined;
  const runDetailOpen = route.page === "detail" && Boolean(route.runId) && !route.scenarioId;
  // A Run's detail is a page of the Run list; its browser replay and report are pages of their own in the tree.
  const navPage: NavPage = page === "detail" ? (runDetailOpen ? "analysis" : "scenarios") : page === "scenario" ? "scenarios" : page === "monitor" ? "start" : page === "case" ? "alerts" : page as NavPage;
  // Compare is a sidebar group; the route says which sub-page is open (the first child is the default).
  const navView = analysisTarget
    ? analysisTarget.runId ? analysisTarget.view ?? "overview" : "list"
    : route.page === "alerts"
        ? route.rule ?? "all"
        : route.page === "memory"
        ? route.tab ?? "knowledge"
        : route.page === "environments" && !route.name
          ? route.view ?? "list"
          : undefined;
  // List pages have no visible h1 of their own; the shell gives screen readers the page name the sidebar shows.
  const pageHeading = (() => {
    if (page === "detail" || page === "monitor" || page === "case" || page === "scenario") return undefined;
    if (page === "environments" && route.page === "environments" && route.name) return undefined;
    if (page === "analysis" && analysisTarget?.runId && analysisTarget.view === "report") return undefined;
    return NAV_ITEMS.find((item) => item.page === navPage && (item.view == null || item.view === navView))?.label;
  })();
  const runTitle = (run: { scenario?: string; run_id: string }) => {
    const scenario = scenarios.find((item) => item.id === run.scenario);
    // A quick-Run with no catalog scenario stores "" (not absent), and "" ?? x still is "" — fall back on emptiness, not just nullishness.
    return scenario?.title && scenario.title !== scenario.id ? `${scenario.id} · ${scenario.title}` : run.scenario || run.run_id;
  };
  // A Run that is still going opens on its live page; a finished one on its analysis.
  const openRunStep = (runId: string, seq?: number) => { if (seq == null) openRunDetail(runId); else { setPendingStep(runId, seq); navigate({ page: "monitor", runId }); } };
  const openRunDetail = (runId: string) => navigate(benchmarkRunReference(runId)
    ? { page: "analysis", runId, view: "overview" }
    : isActiveRunStatus(runs.find((item) => item.run_id === runId)?.status)
      ? { page: "monitor", runId }
      : { page: "detail", runId, view: "scenario" });
  const openScenario = (id: string) => navigate({ page: "detail", scenarioId: id });
  useEffect(() => {
    if (!watchingFor) return undefined;
    const fresh = runs.find((run) => !watchingFor.has(run.run_id) && !run.run_id.startsWith("ui-"));
    if (fresh) { setWatchingFor(null); navigate({ page: "monitor", runId: fresh.run_id }); }
    return undefined;
  }, [watchingFor, runs]);
  // The 30s timeout is separate from the polling effect: a refresh that brings
  // no new Run must not restart the clock and leave the launch page spinning.
  useEffect(() => {
    if (!watchingFor) return undefined;
    const timer = setTimeout(() => {
      setWatchingFor(null);
      setStartKey((key) => key + 1);
      toast.error(t("Run이 30초 안에 나타나지 않았습니다. 시작 화면으로 돌아갑니다."));
    }, 30_000);
    return () => clearTimeout(timer);
  }, [watchingFor]);
  // Under "Run 실행": the Runs going now first, then the newest, three in all.
  const sidebarRuns = useMemo(() => {
    const listed = runs.filter((run) => !run.run_id.startsWith("ui-"));
    const newestFirst = [...listed].sort((a, b) => (b.started_at ?? "").localeCompare(a.started_at ?? ""));
    const going = newestFirst.filter((run) => isActiveRunStatus(run.status));
    const rest = newestFirst.filter((run) => !isActiveRunStatus(run.status));
    return [...going, ...rest].slice(0, 3).map((run) => ({ id: run.run_id, title: runTitle(run), state: isActiveRunStatus(run.status) ? ("running" as const) : run.status === "stopped" || run.status === "interrupted" ? ("stopped" as const) : ("ended" as const) }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runs, scenarios]);
  useRunNotifications(runs, runTitle, (run) => navigate({ page: "detail", runId: run.run_id, view: "scenario" }), route.page === "monitor" ? route.runId : undefined);

  return (
    <div className={`app ${dark ? "dark" : "light"}`}>
      <BackendStatusBanner />
      <EnvironmentProvider value={environmentState}>
      <SidebarProvider open={!sidebarCollapsed} onOpenChange={(open) => setSidebarCollapsed(!open)} style={{ "--sidebar-width": "12.5rem", "--sidebar-width-icon": "3rem" } as CSSProperties} className="app-body min-h-0">
        <AppSidebar page={navPage} view={navView} onHome={() => navigate({ page: "home" })} onSelect={selectNav} onOpenEnvironments={() => navigate({ page: "environments" })} user={user} onLogout={onLogout} preferences={{ mode, density, timezone, assistantEnabled, onAssistantEnabledChange: changeAssistantEnabled, onModeChange: setMode, onDensityChange: setDensity, onTimezoneChange: setTimezone }} />
        <SidebarInset className="app-content min-h-0 overflow-hidden">
          <AppHeader
            pageHeading={pageHeading}
            runningCount={running}
            activeRuns={activeRuns}
            batchProgress={batchProgress}
            onOpenRuns={() => navigate({ page: "analysis" })}
            onOpenRun={openRunDetail}
            onOpenAlerts={(rule) => navigate(rule ? { page: "alerts", rule } : { page: "alerts" })}
            onOpenPalette={() => setPaletteOpen(true)}
            onOpenStart={() => openStart()}
          />
          <div className="flex min-h-0 min-w-0 flex-1">
          {(page === "start" || (page === "monitor" && monitorPane)) && (
            <RunPane runs={runs.filter((run) => !run.run_id.startsWith("ui-"))} kind={page === "start" ? startEnvironmentKind : route.page === "monitor" ? benchmarkRunReference(route.runId)?.kind ?? "js" : "js"} openRunId={route.page === "monitor" ? route.runId : undefined} titleOf={runTitle} onNew={() => openStart()} onQuick={() => void startQuick()} quickPending={quickPending} onOpen={(runId) => navigate({ page: "monitor", runId })} onStop={(run) => void stop(run)} onDelete={async (run) => { await remove(run); if (route.page === "monitor" && route.runId === run.run_id) openStart(); }} />
          )}
          <div className="flex min-h-0 min-w-0 flex-1 flex-col">
          {/* On a phone the sidebar is a closed sheet, so the page name the active row would give is shown here instead. */}
          {pageHeading && !(page === "analysis" && analysisTarget?.runId) && <div role="region" aria-label={t(pageHeading)} className="shrink-0 border-b border-border px-4 py-2 text-sm font-semibold md:hidden">{t(pageHeading)}</div>}
          <Suspense fallback={<PageFallback />}>
          {page === "home" ? (
            <OverviewPage runs={rangedRuns} scenarios={scenarios} onOpenFindings={() => navigate({ page: "findings" })} onOpenLive={() => navigate({ page: "start" })} onOpenAlerts={(rule) => navigate(rule ? { page: "alerts", rule } : { page: "alerts" })} experiment={route.page === "home" && route.experiment} onOpenScenario={openScenario} onOpenRun={openRunDetail} onOpenRuns={() => navigate({ page: "analysis" })} onOpenExperiment={() => navigate({ page: "home", experiment: true })} onBackAssessment={() => navigate({ page: "home" })} />
          ) : page === "environments" && route.page === "environments" && route.name ? (
            <EnvironmentDetailPage key={route.name} name={route.name} onBack={() => navigate({ page: "environments" })} onOverview={() => navigate({ page: "home" })} onOpenRun={openRunDetail} onDeleted={() => navigate({ page: "environments" })} onDialogOpenChange={setEnvironmentDialogOpen} />
          ) : page === "environments" && route.page === "environments" && route.view === "graph" ? (
            <AssetGraphPage onOpenEnv={(name) => navigate({ page: "environments", name })} />
          ) : page === "environments" ? (
            <EnvironmentsPage onOpen={() => navigate({ page: "home" })} onOpenDetail={(name) => navigate({ page: "environments", name })} onRegisterOpenChange={setEnvironmentDialogOpen} />
          ) : page === "roe_results" ? (
            <RoeResultsPage runs={rangedRuns} scenarios={scenarios} historyLoaded={historyLoaded} onOpenRun={openRunStep} />
          ) : page === "roe" ? (
            <RoePage author={user?.name || user?.email || ""} key={route.page === "roe" ? route.environmentId || "all" : "all"} environmentId={route.page === "roe" ? route.environmentId : undefined} onBack={route.page === "roe" && route.environmentId ? () => navigate({ page: "environments", name: route.environmentId }) : undefined} />
          ) : page === "start" ? (
            <StartPage key={startKey} scenarios={scenarios} scenariosLoading={scenariosLoading} scenariosError={scenariosError} onRetryScenarios={reloadScenarios} scenarioRequest={scenarioRequest} knownModels={knownModels} start={start} onStarted={() => {
              const runId = lastStartedRunId.current;
              if (runId) { setWatchingFor(null); navigate({ page: "monitor", runId }); return; }
              setWatchingFor(new Set(runs.map((run) => run.run_id)));
            }} onBenchmarkStarted={(kind, jobId) => navigate({ page: "monitor", runId: `benchmark-${kind}-${jobId}` })} onEnvironmentKindChange={setStartEnvironmentKind} />
          ) : page === "scenarios" ? (
            <ScenarioLibraryPage
              scenarios={scenarios}
              loading={scenariosLoading}
              runs={runs}
              error={scenariosError}
              onRetry={reloadScenarios}
              initialCreate={route.page === "scenarios" && route.create}
              onSaved={(saved) => setScenarios((current) => current.some((item) => item.id === saved.id) ? current.map((item) => item.id === saved.id ? { ...item, ...saved } : item) : [...current, saved])}
              onDeleted={(id) => setScenarios((current) => current.filter((item) => item.id !== id))}
              onRun={(id) => openStart(id)}
              onRunBenchmarkTask={(task, targetIp, environment) => window.location.assign(`/start?environment=${encodeURIComponent(environment)}&task=${encodeURIComponent(task)}${targetIp ? `&target_ip=${encodeURIComponent(targetIp)}` : ""}`)}
              onOpenBenchmarkRun={openRunDetail}
              onAnalyze={(id) => navigate({ page: "scenario", scenarioId: id })}
              onCreate={() => navigate({ page: "scenario_builder" })}
              onOpenInBuilder={(id, clone) => navigate({ page: "scenario_builder", scenarioId: id, clone: clone || undefined })}
            />
          ) : page === "scenario" && route.page === "scenario" ? (
            <ScenarioDetailPage
              scenarioId={route.scenarioId}
              runs={runs}
              onBack={() => navigate({ page: "scenarios" })}
              onRun={(id) => openStart(id)}
              onOpenBuilder={(id, clone) => navigate({ page: "scenario_builder", scenarioId: id, clone: clone || undefined })}
              onOpenRun={openRunDetail}
              onOpenEvaluation={openScenario}
            />
          ) : page === "scenario_builder" ? (
            <ScenarioBuilderPage
              scenarios={scenarios}
              scenariosLoading={scenariosLoading}
              environmentId={route.page === "scenario_builder" ? route.environmentId : undefined}
              draftId={route.page === "scenario_builder" ? route.draftId : undefined}
              scenarioId={route.page === "scenario_builder" ? route.scenarioId : undefined}
              clone={route.page === "scenario_builder" ? route.clone : undefined}
              onBack={() => navigate({ page: "scenarios" })}
              onDraft={(environmentId, draftId) => navigate({ page: "scenario_builder", environmentId, draftId: draftId || undefined })}
            />
          ) : page === "alerts" ? (
            <AlertsPage key={route.page === "alerts" ? `${route.rule ?? ""}|${route.severity ?? ""}` : ""} initialRule={route.page === "alerts" ? route.rule : undefined} initialSeverity={route.page === "alerts" ? route.severity : undefined} onOpenRun={openRunDetail} onOpenCase={(caseId) => navigate({ page: "case", caseId })} />
          ) : route.page === "case" ? (
            <CasePage key={route.caseId} caseId={route.caseId} onBack={() => navigate({ page: "alerts" })} onOpenRun={openRunStep} onOpenCase={(caseId) => navigate({ page: "case", caseId })} />
          ) : page === "findings" ? (
            <FindingsPage onOpenScenario={openScenario} onStartRun={(scenarioId) => openStart(scenarioId)} onOpenRun={(runId) => navigate({ page: "analysis", runId, view: "findings" })} />
          ) : page === "policy_decisions" ? (
            <PolicyDecisionsPage onOpenRun={openRunDetail} />
          ) : page === "attack" ? (
            <AttackPage key={route.page === "attack" ? `${route.technique ?? ""}|${route.runId ?? ""}` : ""} runs={rangedRuns} scenarios={scenarios} historyLoaded={historyLoaded} initialTechnique={route.page === "attack" ? route.technique : undefined} initialRunId={route.page === "attack" ? route.runId : undefined} onOpenRun={openRunDetail} />
          ) : page === "threat" ? (
            <ThreatPulsePage />
          ) : page === "tools" ? (
            <ToolCatalogPage />
          ) : page === "llm" ? (
            <LlmPage />
          ) : page === "memory" ? (
            <MemoryPage tab={route.page === "memory" ? (route.tab ?? "knowledge") : "knowledge"} />
          ) : page === "monitor" && route.page === "monitor" ? (
            benchmarkRunReference(route.runId) ? <BenchmarkLiveRunPage
              key={route.runId}
              runId={route.runId}
              onTogglePane={() => setMonitorPane((open) => { const next = !open; try { localStorage.setItem("tempera-run-pane", next ? "open" : "closed"); } catch { /* storage unavailable */ } return next; })}
            /> : <LiveRunPage
              key={route.runId}
              runId={route.runId}
              run={runs.find((item) => item.run_id === route.runId)}
              title={(() => { const found = runs.find((item) => item.run_id === route.runId); const scenario = scenarios.find((item) => item.id === found?.scenario); return scenario?.title && scenario.title !== scenario.id ? `${scenario.id} · ${scenario.title}` : found?.scenario ?? route.runId; })()}
              onStop={() => { const target = runs.find((item) => item.run_id === route.runId); return target ? stop(target) : undefined; }}
              onTogglePane={() => setMonitorPane((open) => { const next = !open; try { localStorage.setItem("tempera-run-pane", next ? "open" : "closed"); } catch { /* storage unavailable */ } return next; })}
              onOpenRun={(runId) => navigate({ page: "monitor", runId })}
            />
          ) : analysisTarget && !analysisTarget.runId ? (
            <RunListPage runs={rangedRuns.filter((item) => !isActiveRunStatus(item.status) && !item.run_id.startsWith("ui-"))} historyLoaded={historyLoaded} titleOf={runTitle} onOpen={(runId) => navigate({ page: "analysis", runId, view: "overview" })} />
          ) : analysisTarget ? (
            analysisTarget.runId && benchmarkRunReference(analysisTarget.runId) ? (
              <BenchmarkRunAnalysis key={analysisTarget.runId} runId={analysisTarget.runId} view={analysisTarget.view ?? "overview"} onView={(view) => navigate({ page: "analysis", runId: analysisTarget.runId!, view })} onBack={() => navigate({ page: "analysis" })} />
            ) : analysisRun ? (
              <RunAnalysisPage
                key={analysisRun.run_id}
                view={analysisTarget.view ?? "overview"}
                run={analysisRun}
                title={runTitle(analysisRun)}
                onView={(view) => navigate({ page: "analysis", runId: analysisRun.run_id, view })}
                onBack={() => navigate({ page: "analysis", experiment: true })}
                previous={previousRun(finishedRuns, analysisRun)}
                onOpenRun={(runId) => navigate({ page: "analysis", runId, view: "overview" })}
              />
            ) : (
              <p className="m-0 px-6 py-16 text-center text-sm text-muted-foreground">{!historyLoaded ? t("Run을 불러오는 중…") : t("Run을 찾을 수 없습니다.")}</p>
            )
          ) : page === "detail" ? (
            <RunDetailPage
              availableRuns={runs}
              historyLoaded={historyLoaded}
              selectedRun={selected}
              scenarioId={route.page === "detail" ? route.scenarioId : undefined}
              runId={route.page === "detail" ? route.runId : undefined}
              pressureBasis={route.page === "detail" ? route.pressureBasis : undefined}
              view={route.page === "detail" ? route.view : undefined}
              navigate={navigate}
            />
          ) : null}
          </Suspense>
          </div>
          </div>
        </SidebarInset>
      </SidebarProvider>
      </EnvironmentProvider>
      {assistantEnabled && page !== "monitor" && !(page === "environments" && environmentDialogOpen) && <AssistantWidget
          page={page}
          runId={selected?.run_id}
          scenarioId={route.page === "detail" ? route.scenarioId : undefined}
        />}
      <Toaster />
      <ContractReviewDialog />
      <QuickTargetDialog />
      <ConfirmHost />
      <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} entries={paletteEntries} />
    </div>
  );
}
