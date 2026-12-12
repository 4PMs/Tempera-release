import { lazy, Suspense, useEffect, useState } from "react";
import { api } from "../../api/client";
import { t } from "@/i18n";
import { Skeleton } from "@/components/ui/skeleton";
import type { AnalysisView } from "../../app/routes";
import type { PageRun } from "../run-history/types";
import { useRunAnalysis } from "../analysis/useRunAnalysis";
import { AttackFlowTab } from "./AttackFlowTab";
import { FindingsTab } from "./FindingsTab";
import { OverviewTab } from "./OverviewTab";
import { AgentStepsTab } from "./AgentStepsTab";
import { EvidenceTab } from "./EvidenceTab";
import { ReplayTab } from "../browser-mirror/ReplayTab";
import { RunAnalysisHeader } from "./RunAnalysisHeader";
import { SchedulerPanel } from "./SchedulerPanel";
import { FindingVerificationPanel } from "./FindingVerificationPanel";
import { useMobileReport } from "./MobileSections";

const ReportEditor = lazy(() => import("../report/ReportEditor").then((module) => ({ default: module.ReportEditor })));


type Props = {
  /** Which page of the Run is open: each is a page under Run analysis in the sidebar. */
  view: AnalysisView;
  run: PageRun & { error?: string | null };
  /** What the Run is called (its scenario). */
  title: string;
  onView: (view: AnalysisView) => void;
  onBack: () => void;
  /** The Run before this one in the same scenario, and the way to open it. */
  previous?: PageRun;
  onOpenRun: (runId: string) => void;
};

/**
 * One Run opened from the Run list. Each of its pages is one thing and has its own place in the sidebar: the core result (Overview), the
 * attack path, the agent's steps, the policy decisions, what was declared against what was observed, the findings, the evidence. The step
 * chosen on one page is the step shown on the next.
 */
export function RunAnalysis({ view, run, title, onView, onBack, previous, onOpenRun }: Props) {
  const [selected, setSelected] = useState<number | undefined>();
  const [goalScore, setGoalScore] = useState<{ verdict: string; goal_met: boolean | null } | null>();
  const { rows, stages, artifacts, usage, weaknesses, normalizedFindings, graph, config, loading } = useRunAnalysis(run.run_id, view !== "replay" && view !== "report", view !== "evidence");
  useEffect(() => {
    setGoalScore(undefined);
    let active = true;
    api.getGoalScore(run.run_id).then((score) => { if (active) setGoalScore(score); }).catch(() => { if (active) setGoalScore(null); });
    return () => { active = false; };
  }, [run.run_id]);
  const independentlyScored = goalScore?.verdict === "met" || goalScore?.verdict === "not_met";
  const displayedRun = independentlyScored ? { ...run, goal_success: goalScore?.goal_met ?? undefined } : run;
  const mobile = useMobileReport(run.run_id);
  const openStep = (seq: number) => { setSelected(seq); onView("flow"); };

  return (
    <section className="flex min-h-0 flex-1 flex-col" aria-label={t("Run 분석")}>
      <RunAnalysisHeader runId={run.run_id} title={title} view={view} onView={onView} onBack={onBack} />

      {/* The report is an editor with panes of its own: it fills the height instead of scrolling with the page. */}
      <div className={view === "report" ? "flex min-h-0 flex-1 flex-col overflow-hidden" : "min-h-0 flex-1 overflow-y-auto"}>
        {view === "replay" ? (
          <ReplayTab run={run} />
        ) : view === "report" ? (
          <Suspense fallback={<div className="grid gap-3 p-6"><Skeleton className="h-28 w-full" /></div>}><ReportEditor runId={run.run_id} /></Suspense>
        ) : view === "evidence" ? (
          <EvidenceTab run={run} rows={rows} artifacts={artifacts} loading={loading} selected={selected} onSelect={setSelected} onOpenStep={openStep} />
        ) : loading || (view === "overview" && mobile === undefined) ? (
          <div className="grid gap-3 p-6"><Skeleton className="h-28 w-full" /><Skeleton className="h-40 w-full" /></div>
        ) : view === "trace" ? (
          <AgentStepsTab run={displayedRun} title={title} rows={rows} stages={stages} usage={usage} config={config} selected={selected} onSelect={setSelected} />
        ) : view === "findings" ? (
          <><FindingsTab runId={run.run_id} weaknesses={weaknesses} normalizedFindings={normalizedFindings} rows={rows} onOpenStep={openStep} /><FindingVerificationPanel runId={run.run_id} /></>
        ) : view === "flow" ? (
          <AttackFlowTab runId={run.run_id} rows={rows} weaknesses={weaknesses} graph={graph} selected={selected} onSelect={setSelected} />
        ) : (
          <OverviewTab run={displayedRun} rows={rows} stages={stages} usage={usage} weaknesses={weaknesses} config={config} title={title} previous={previous} onOpenRun={onOpenRun} onOpen={(next, seq) => { if (seq != null) setSelected(seq); onView(next); }} mobile={mobile} />
        )}
      </div>
      {view === "flow" && <SchedulerPanel runId={run.run_id} />}
    </section>
  );
}
