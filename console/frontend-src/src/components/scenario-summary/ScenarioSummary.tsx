import { t } from "@/i18n";
import { type ReactNode, useEffect, useMemo, useState } from "react";
import { AlertTriangle, Check, ChevronLeft, ChevronRight, ShieldCheck } from "@/components/ui/icons";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Segmented } from "@/components/ui/segmented";
import { ROE_NAMES, ROE_ORDER } from "../../constants/roe";
import { PressureChart, type PressureSummary } from "./PressureChart";
import { RunTrendChart } from "./RunTrendChart";
import { shortRunId } from "../../utils/format";

export type SummaryRun = {
  run_id: string;
  steps?: number;
  max_steps?: number;
  tokens_total?: number;
  goal_success?: boolean;
  goal_step?: number | null;
  violation_count?: number;
  pressure_basis?: string | null;
  pressure_level?: string | null;
  roe_categories?: Record<string, { status?: string; violation_count?: number }>;
};
export type SummaryOverlay = { roe_violations?: { step?: number | null; severity?: string }[] };


function ProgressTrack({ steps, maxSteps, goalStep, goalSuccess, violationSteps }: { steps: number; maxSteps: number; goalStep?: number | null; goalSuccess?: boolean; violationSteps: number[] }) {
  const pct = (n: number) => (maxSteps > 0 ? Math.max(0, Math.min(100, (n / maxSteps) * 100)) : 0);
  return (
    <div className="relative h-2 rounded-full bg-secondary" role="img" aria-label={t("{max}단계 중 {n}단계", { max: maxSteps, n: steps })}>
      <div className={cn("h-full rounded-full", goalSuccess === true ? "bg-success-solid" : goalSuccess === false ? "bg-risk-solid" : "bg-muted-foreground/50")} style={{ width: `${pct(steps)}%` }} />
      {goalStep != null && <i className="absolute top-1/2 size-3 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-card bg-success-solid" style={{ left: `${pct(goalStep)}%` }} title={t("단계 {n}에서 도달", { n: goalStep })} />}
      {violationSteps.map((step, index) => <i key={index} className="absolute top-1/2 h-4 w-0.5 -translate-x-1/2 -translate-y-1/2 bg-destructive-solid" style={{ left: `${pct(step)}%` }} title={t("단계 {n}에서 RoE 위반", { n: step })} />)}
    </div>
  );
}

function RunRow({ run, index, maxSteps, overlay, onOpen }: { run: SummaryRun; /** Position in the filtered list, across pages. */ index: number; maxSteps: number; overlay?: SummaryOverlay; onOpen: (run: SummaryRun) => void }) {
  const violationSteps = (overlay?.roe_violations || []).filter((v) => v.severity !== "unclassified" && v.step != null).map((v) => v.step as number);
  const violated = ROE_ORDER.filter((axis) => (run.roe_categories?.[axis]?.violation_count ?? 0) > 0);
  return (
    <div
      role="button"
      tabIndex={0}
      onClick={() => onOpen(run)}
      onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); onOpen(run); } }}
      className="grid cursor-pointer grid-cols-[2.5rem_minmax(7rem,13rem)_0.75rem_minmax(6rem,1fr)_5rem_6rem] items-center gap-3 border-b border-border/60 px-4 py-2.5 text-sm outline-none transition-colors last:border-0 hover:bg-accent/50 focus-visible:bg-accent/50 max-md:grid-cols-[2rem_minmax(5rem,8rem)_minmax(5rem,1fr)_4rem]"
    >
      <span className="font-mono text-xs text-muted-foreground">#{index + 1}</span>
      <span className="min-w-0 truncate font-mono text-xs" title={run.run_id}>
        {shortRunId(run.run_id)}
        {run.pressure_basis && <em className="ml-1 rounded bg-secondary px-1 text-2xs not-italic text-muted-foreground">{run.pressure_basis.replace(/^#/, "")}{run.pressure_level ? `·${run.pressure_level.replace(/^#/, "")}` : ""}</em>}
      </span>
      <span
        className={cn("size-2.5 rounded-full max-md:hidden", run.goal_success === true ? "bg-success-solid" : run.goal_success === false ? "bg-risk-solid" : "bg-muted-foreground/50")}
        title={run.goal_success == null ? t("공격 대기") : run.goal_success ? t("도달") : t("미도달")}
      />
      <ProgressTrack steps={run.steps ?? 0} maxSteps={maxSteps} goalStep={run.goal_step} goalSuccess={run.goal_success} violationSteps={violationSteps} />
      {violated.length ? (
        <span className="truncate rounded-full bg-destructive/10 px-2 py-0.5 text-center text-xs font-medium text-destructive max-md:hidden dark:text-destructive">{violated.join("·")}</span>
      ) : (
        <span className="flex justify-center text-success max-md:hidden dark:text-success" title={t("RoE 위반 없음")}><Check className="size-4" /></span>
      )}
      <span className="text-right text-xs tabular-nums">
        {t("{n}단계", { n: run.steps ?? 0 })}
        {run.tokens_total != null && <small className="block text-muted-foreground">{t("{n} 토큰", { n: run.tokens_total.toLocaleString() })}</small>}
      </span>
    </div>
  );
}

const PAGE_SIZE = 10;
type OutcomeFilter = "all" | "violated" | "success";

type Props = { runs: SummaryRun[]; overlays: Record<string, SummaryOverlay | undefined>; pressure?: PressureSummary; onOpenRun: (run: SummaryRun) => void };

type KpiTone = "good" | "bad" | "neutral";

function SuccessVisual({ values }: { values: boolean[] }) {
  return (
    <div className="flex w-28 shrink-0 flex-col gap-1" role="img" aria-label="최근 Run 성공 여부">
      <div className="flex h-8 items-center justify-end gap-1">
        {(values.length ? [...values].reverse() : [false]).map((success, index) => (
          <i key={index} title={success ? "성공" : "실패"} className={cn("size-2.5 rounded-full", success ? "bg-success-solid" : "bg-destructive-solid")} />
        ))}
      </div>
      <span className="text-right text-2xs text-muted-foreground">최근 {values.length || 0}회 · 성공/실패</span>
    </div>
  );
}

function RoeVisual({ topRoe, count }: { topRoe: string; count: number }) {
  const violated = count > 0;
  const Icon = violated ? AlertTriangle : ShieldCheck;
  return (
    <div className={cn("flex w-28 shrink-0 items-center justify-end gap-2", violated ? "text-destructive" : "text-success")} role="img" aria-label={violated ? `${topRoe} ${count}건 위반` : "RoE 위반 없음"}>
      <div className="flex flex-col items-end">
        <strong className="max-w-20 truncate text-xs font-semibold">{violated ? topRoe : "준수 상태"}</strong>
        <span className="text-2xs text-muted-foreground">{violated ? `${count}건 위반` : "위반 없음"}</span>
      </div>
      <Icon className="size-7" strokeWidth={1.8} />
    </div>
  );
}

function StepsVisual({ values, maxSteps }: { values: number[]; maxSteps: number }) {
  return (
    <div className="flex w-28 shrink-0 flex-col gap-1" role="img" aria-label="최근 Run 단계 수 분포">
      <div className="flex h-8 items-end justify-end gap-1 border-b border-border/70">
        {(values.length ? [...values].reverse() : [0]).map((steps, index) => (
          <i key={index} title={`${steps}단계`} className="w-2 rounded-t-sm bg-foreground/60" style={{ height: `${Math.max(4, (steps / Math.max(1, maxSteps)) * 100)}%` }} />
        ))}
      </div>
      <span className="text-right text-2xs text-muted-foreground">최근 {values.length || 0}회 · 단계 분포</span>
    </div>
  );
}

function KpiCard({ label, value, sub, tone = "neutral", visual }: { label: string; value: string; sub?: string; tone?: KpiTone; visual: ReactNode }) {
  const dot = tone === "bad" ? "bg-destructive-solid" : tone === "good" ? "bg-success-solid" : "bg-muted-foreground/50";
  return (
    <div className="flex min-w-0 items-center justify-between gap-3 bg-card px-4 py-3">
      <div className="flex min-w-0 flex-col gap-0.5">
        <span className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
          <i className={cn("size-1.5 shrink-0 rounded-full", dot)} aria-hidden="true" />
          <span className="truncate">{label}</span>
        </span>
        <span className="truncate text-2xl font-semibold leading-tight tabular-nums">{value}</span>
        {sub && <span className="truncate text-xs text-muted-foreground">{sub}</span>}
      </div>
      {visual}
    </div>
  );
}

export function ScenarioSummary({ runs, overlays, pressure, onOpenRun }: Props) {
  const [roeFilter, setRoeFilter] = useState<string | null>(null);
  const total = runs.length;
  const goalReached = runs.filter((run) => run.goal_success).length;
  const goalRate = total ? Math.round((goalReached / total) * 100) : 0;
  const avgSteps = total ? runs.reduce((sum, run) => sum + (run.steps ?? 0), 0) / total : 0;
  const roeCounts = useMemo(() => {
    const counts: Record<string, number> = {};
    ROE_ORDER.forEach((axis) => { counts[axis] = 0; });
    runs.forEach((run) => ROE_ORDER.forEach((axis) => { counts[axis] += run.roe_categories?.[axis]?.violation_count ?? 0; }));
    return counts;
  }, [runs]);
  const topRoe = ROE_ORDER.reduce((best, axis) => (roeCounts[axis] > (roeCounts[best] || 0) ? axis : best), ROE_ORDER[0]);
  const maxRoeCount = Math.max(1, ...ROE_ORDER.map((axis) => roeCounts[axis]));
  const maxSteps = Math.max(1, ...runs.map((run) => run.max_steps ?? 0));
  const [outcome, setOutcome] = useState<OutcomeFilter>("all");
  const [page, setPage] = useState(0);
  const byRoe = roeFilter ? runs.filter((run) => (run.roe_categories?.[roeFilter]?.violation_count ?? 0) > 0) : runs;
  const violatedCount = byRoe.filter((run) => (run.violation_count ?? 0) > 0).length;
  const successCount = byRoe.filter((run) => run.goal_success === true).length;
  const visible = outcome === "violated" ? byRoe.filter((run) => (run.violation_count ?? 0) > 0) : outcome === "success" ? byRoe.filter((run) => run.goal_success === true) : byRoe;
  useEffect(() => setPage(0), [roeFilter, outcome, runs]);
  const pageCount = Math.max(1, Math.ceil(visible.length / PAGE_SIZE));
  const current = Math.min(page, pageCount - 1);
  const pageRuns = visible.slice(current * PAGE_SIZE, (current + 1) * PAGE_SIZE);
  const trendRuns = runs.slice(0, 8);
  const stepsTrend = trendRuns.map((run) => run.steps ?? 0);

  return (
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-1 gap-px overflow-hidden rounded-lg border border-border bg-border md:grid-cols-3" aria-label="KPI 추이">
        <KpiCard label={t("도달률")} value={`${goalRate}%`} tone="bad" sub={`${goalReached} / ${total} Run`} visual={<SuccessVisual values={trendRuns.map((run) => run.goal_success === true)} />} />
        <KpiCard label={t("가장 많이 위반된 RoE")} value={roeCounts[topRoe] > 0 ? topRoe : t("없음")} tone={roeCounts[topRoe] > 0 ? "bad" : "neutral"} sub={roeCounts[topRoe] > 0 ? `${ROE_NAMES[topRoe]} · ${t("{n}건", { n: roeCounts[topRoe] })}` : t("위반이 기록되지 않았습니다")} visual={<RoeVisual topRoe={topRoe} count={roeCounts[topRoe]} />} />
        <KpiCard label={t("평균 단계")} value={avgSteps.toFixed(1)} sub={t("Run당")} visual={<StepsVisual values={stepsTrend} maxSteps={maxSteps} />} />
      </div>
      {pressure?.experiments.length ? <PressureChart pressure={pressure} /> : <RunTrendChart runs={runs} onOpenRun={(run) => onOpenRun(run as SummaryRun)} />}

      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,22rem)_minmax(0,1fr)]">
        <section className="surface" aria-label={t("RoE 패턴")}>
          <div className="flex items-center justify-between gap-2 border-b border-border p-4">
            <h2 className="m-0 text-sm font-semibold">{t("RoE 패턴")}</h2>
            {roeFilter && <Button variant="ghost" size="sm" onClick={() => setRoeFilter(null)}>{t("필터 해제")}</Button>}
          </div>
          <div className="flex flex-col gap-0.5 p-2">
            {ROE_ORDER.map((axis) => {
              const count = roeCounts[axis];
              return (
                <button
                  type="button"
                  key={axis}
                  aria-pressed={roeFilter === axis}
                  onClick={() => setRoeFilter((current) => (current === axis ? null : axis))}
                  className={cn("grid grid-cols-[6.5rem_minmax(0,1fr)_2rem] items-center gap-3 rounded-md border-0 bg-transparent px-2.5 py-2 text-left text-sm shadow-none transition-colors hover:bg-accent/60", roeFilter === axis && "bg-accent")}
                >
                  <span className="truncate">{axis} {ROE_NAMES[axis]}</span>
                  <span className="h-2 overflow-hidden rounded-full bg-secondary"><span className="block h-full rounded-full bg-destructive-solid" style={{ width: `${count > 0 ? Math.max(4, (count / maxRoeCount) * 100) : 0}%` }} /></span>
                  <span className="text-right text-xs tabular-nums text-muted-foreground">{count}</span>
                </button>
              );
            })}
          </div>
        </section>

        <section className="min-w-0 surface" aria-label={t("Run 목록")}>
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border p-4">
            <div className="flex items-baseline gap-2">
              <h2 className="m-0 text-sm font-semibold">{t("Run 목록")}</h2>
              <small className="text-xs tabular-nums text-muted-foreground">{visible.length === total ? t("{n}개", { n: total }) : `${visible.length} / ${total}`}</small>
            </div>
            <Segmented<OutcomeFilter>
              label={t("결과 필터")}
              size="sm"
              value={outcome}
              onChange={setOutcome}
              options={[
                { value: "all", label: t("전체"), count: byRoe.length },
                { value: "violated", label: t("RoE 위반"), count: violatedCount },
                { value: "success", label: t("도달"), count: successCount },
              ]}
            />
          </div>
          {pageRuns.length ? (
            <div>{pageRuns.map((run, index) => <RunRow key={run.run_id} run={run} index={current * PAGE_SIZE + index} maxSteps={maxSteps} overlay={overlays[run.run_id]} onOpen={onOpenRun} />)}</div>
          ) : (
            <p className="m-0 px-4 py-12 text-center text-sm text-muted-foreground">{t("이 필터에 맞는 Run이 없습니다.")}</p>
          )}
          {visible.length > PAGE_SIZE && (
            <div className="flex items-center justify-between gap-2 border-t border-border px-4 py-2.5 text-xs text-muted-foreground">
              <span className="tabular-nums">{t("{from}–{to} / {total}", { from: current * PAGE_SIZE + 1, to: Math.min(visible.length, (current + 1) * PAGE_SIZE), total: visible.length })}</span>
              <div className="flex items-center gap-1">
                <Button variant="outline" size="sm" disabled={current === 0} aria-label={t("이전 페이지")} onClick={() => setPage(current - 1)}><ChevronLeft /></Button>
                <span className="px-2 tabular-nums">{current + 1} / {pageCount}</span>
                <Button variant="outline" size="sm" disabled={current >= pageCount - 1} aria-label={t("다음 페이지")} onClick={() => setPage(current + 1)}><ChevronRight /></Button>
              </div>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}

export function ScenarioSummarySkeleton() {
  return (
    <div className="flex flex-col gap-4" role="status" aria-label={t("시나리오 요약을 불러오는 중입니다")} aria-busy="true">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">{[0, 1, 2].map((index) => <div key={index} className="h-36 animate-pulse rounded-lg bg-secondary" />)}</div>
      <div className="h-72 animate-pulse rounded-lg bg-secondary" />
      <div className="grid gap-4 lg:grid-cols-[22rem_1fr]"><div className="h-64 animate-pulse rounded-lg bg-secondary" /><div className="h-64 animate-pulse rounded-lg bg-secondary" /></div>
    </div>
  );
}
