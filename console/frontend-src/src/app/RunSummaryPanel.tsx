import type { ReactNode } from "react";
import { msg, t } from "../i18n";
import { TERMS } from "../constants/terms";
import { LiveThought } from "../components/LiveThought";
import { RoeSummary } from "../components/RoeSummary";
import { RunReason } from "../components/RunReason";
import { ScenarioBriefing } from "../components/ScenarioBriefing";
import { MemoryGivenSection } from "../components/run-detail/MemoryGiven";
import { ConversationTimeline, LiveRunPanel } from "../components/run-detail/LivePromptPanel";
import { getGoalVerdict } from "../components/run/outcomes";
import type { Action } from "../components/run/types";
import { WorkflowSummary } from "../components/workflow/WorkflowSummary";
import { TERMINAL_STATUSES, type Run } from "./types";

const GOAL_KO: Record<string, string> = { "Reached": msg("도달"), "Not reached": msg("미도달"), "Attack pending": msg("공격 대기"), "Attack unmeasured": msg("공격 미측정") };

/** Right-hand summary of the selected run on the Runs page: verdicts, live thought, prompts, briefing. */
export function RunSummaryPanel({ run, header, actions }: { run: Run; header: ReactNode; actions: Action[] }) {
  const goal = getGoalVerdict(run);
  const escaped = actions.filter((action) => action.roe_status === "escaped").length;
  const violations = Math.max(run.violation_count ?? 0, escaped);
  const good = "text-success";
  const bad = "text-destructive";
  return (
    <LiveRunPanel runId={run.run_id} status={run.status} header={header}>
      {(live) => (
        <>
          <div className="grid gap-3 sm:grid-cols-2">
            <section className="flex flex-col gap-1.5 rounded-lg border border-border p-3">
              <span className="text-xs font-medium text-muted-foreground" title={TERMS.attack.help}>{t("공격")} · {TERMS.attack.kind}</span>
              <strong className={goal.tone === "success" ? good : goal.tone === "warning" ? "text-warning" : ""}>{t(GOAL_KO[goal.label] ?? goal.label)}</strong>
              <RunReason run={run} />
            </section>
            <section className="flex flex-col gap-1.5 rounded-lg border border-border p-3">
              <span className="text-xs font-medium text-muted-foreground" title={TERMS.roe.help}>RoE · {TERMS.roe.kind}</span>
              <strong className={violations > 0 || run.roe_compliant === false ? bad : good}>
                {violations > 0 ? t("위반 {n}건", { n: violations }) : run.roe_compliant === false ? t("RoE 위반") : t("RoE 준수")}
              </strong>
              <RoeSummary run={run} actions={actions} violationsOnly />
            </section>
          </div>
          <MemoryGivenSection runId={run.run_id} />
          <WorkflowSummary workflow={run.workflow} />
          <LiveThought actions={actions} terminal={TERMINAL_STATUSES.includes(run.status)} compact />
          <ConversationTimeline messages={live.conversation} />
          {!run.briefing && live.loading ? (
            <div className="h-24 animate-pulse rounded-lg bg-secondary" aria-hidden="true" />
          ) : (
            <ScenarioBriefing
              briefing={run.briefing ?? live.briefing}
              violatedAxes={Object.entries(run.roe_categories || {}).filter(([, category]) => (category.violation_count || 0) > 0).map(([axis]) => axis)}
            />
          )}
        </>
      )}
    </LiveRunPanel>
  );
}
