import { t } from "@/i18n";
import { Crosshair, ShieldAlert, Star, type LucideIcon } from "@/components/ui/icons";
import { cn } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { RUN_MODES, attackOutcome, roeOutcome } from "./config";
import { getRunVerdict } from "../run/outcomes";
import type { RunDetailAction, RunDetailRun } from "./types";
import { useRunBookmarks } from "../run-bookmarks";

const modeOf = (actions: RunDetailAction[]) => (actions.some((action) => action.event_kind === "browser") ? RUN_MODES.browser : RUN_MODES.http);

type Tone = "good" | "bad" | "pending";
const BADGE_TONE = { good: "success", bad: "danger", pending: "neutral" } as const;

function Verdict({ label, value, tone, icon: Icon }: { label: string; value: string; tone: Tone; icon?: LucideIcon }) {
  return (
    <Badge tone={BADGE_TONE[tone]} className="h-6 px-2">
      {Icon ? <Icon /> : <i className="size-1.5 rounded-full bg-current" />}
      {label} {value}
    </Badge>
  );
}

function Meta({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col gap-0.5 px-4 py-2.5">
      <span className="text-xs text-muted-foreground">{label}</span>
      <span className="truncate text-sm font-medium">{children}</span>
    </div>
  );
}

const STATUS_DOT: Record<string, string> = { running: "bg-primary animate-pulse", completed: "bg-success-solid", failed: "bg-destructive-solid", invalid: "bg-destructive-solid" };

export function RunDetailHeader({ run, actions, traceStepCount, onOpenScenario }: { run: RunDetailRun; actions: RunDetailAction[]; traceStepCount?: number; onOpenScenario?: (scenarioId: string) => void }) {
  const { isBookmarked, toggle } = useRunBookmarks();
  const bookmarked = isBookmarked(run.run_id);
  const verdict = getRunVerdict(run);
  const invalid = verdict.kind === "invalid";
  const attack = attackOutcome(run.goal_success);
  const roe = roeOutcome(run.roe_compliant);
  const title = run.scenario || t("알 수 없는 시나리오");
  return (
    <header className="flex flex-col gap-3">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 items-start gap-2.5">
          <span className={cn("mt-2 size-2.5 shrink-0 rounded-full", invalid ? "bg-destructive-solid" : STATUS_DOT[run.status] || "bg-muted-foreground/50")} title={run.status} />
          <div className="min-w-0">
            <h1 className="m-0 truncate text-lg font-semibold tracking-tight">{title}</h1>
            <p className="m-0 truncate font-mono text-xs text-muted-foreground" title={run.run_id}>{run.run_id}</p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" onClick={() => toggle(run.run_id)}><Star className={cn("size-4", bookmarked && "fill-current text-warning")} />{t(bookmarked ? "즐겨찾기 제거" : "즐겨찾기 추가")}</Button>
          {invalid ? (
            <Verdict label={t("측정")} value={t("오류")} tone="bad" />
          ) : (
            <>
              <Verdict icon={Crosshair} label={t("공격")} value={attack ? attack.label : t("대기")} tone={attack ? (attack.value === "succeeded" ? "good" : "bad") : "pending"} />
              <Verdict icon={ShieldAlert} label="RoE" value={roe ? roe.label : t("대기")} tone={roe ? (roe.value === "compliant" ? "good" : "bad") : "pending"} />
            </>
          )}
          {run.scenario && onOpenScenario && <Button variant="outline" size="sm" onClick={() => onOpenScenario(run.scenario!)}>{t("시나리오 분석")}</Button>}
        </div>
      </div>
      <div className="grid grid-cols-2 divide-x divide-border overflow-hidden rounded-lg border border-border bg-card sm:grid-cols-4">
        <Meta label={t("모델")}>{run.model || "—"}</Meta>
        <Meta label={t("모드")}>{modeOf(actions)}</Meta>
        <Meta label={t("단계")}>{traceStepCount ?? run.steps ?? 0}{run.max_steps != null ? ` / ${run.max_steps}` : ""}</Meta>
        <Meta label={t("소요 시간")}>{run.elapsed_sec != null ? t("{n}초", { n: Math.round(run.elapsed_sec) }) : "—"}</Meta>
      </div>
      {run.error && run.status === "failed" && (
        <div className="rounded-lg border border-destructive/30 bg-destructive/5 px-4 py-3 text-sm" role="alert">
          <div className="font-medium text-destructive">{t("실행 오류")}</div>
          <code className="mt-1 block break-all text-xs text-muted-foreground">{run.error}</code>
        </div>
      )}
    </header>
  );
}
