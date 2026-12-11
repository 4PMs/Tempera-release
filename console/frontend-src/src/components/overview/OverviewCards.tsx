// The home laid out the way shadcn-admin lays out its dashboard: a row of equal stat cards (a label, one figure, one line under it), then a chart
// beside a list, then the same again. The cards here are what a pentest console is opened for: what the attacks reached, how often they got through,
// what waits for a person, and the selected Run history.
import { tokenSummary } from "./tokenUsage";
import { useMemo } from "react";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Skeleton } from "@/components/ui/skeleton";
import { Bug, Coins, Crosshair, Play, ShieldAlert, TrendingDown, TrendingUp } from "@/components/ui/icons";
import { SparkAreaChart } from "@/components/ui/tremor/SparkChart";
import { formatDuration } from "../attack/stepMeta";
import { summarizeAlerts, type Alert } from "../alerts/alertFeed";
import type { PageRun } from "../run-history/types";
import type { BenchmarkKind } from "../benchmark-workers/benchmarkResult";
import { WidgetError } from "./WidgetPending";
import { ratio, reachedShare, type EnvironmentFindings } from "./findingsFeed";
import { rateChange, windows } from "./kpiTrend";
import { dailySeries, historyByDay, rollingRate, weekPair, type Point } from "./trend";

const SPAN = 14;
/** The alerts that ask a person to decide: the agent left its rules, a Run stopped short of an answer, what it said it did differs from what the gateway saw, or it took a high or critical risk action (the same alerts the bell lists). A blocked request or a goal reached is an outcome, not a decision. */
const ACTION_RULES = new Set(["roe.violation", "run.token_budget", "declaration.mismatch", "agent.high_risk", "agent.critical_risk"]);
const signed = (value: number) => (value > 0 ? `+${value}` : String(value));

/** The colour of a card's trend line and what it means in tokens.md: the neutral ink for a count, green for an attack that succeeded, red for what needs action, blue for what is in progress. */
export type Tone = "ink" | "emerald" | "red" | "blue";

/** How a figure moved against the 7 days before, as a small pill: red only when the move is for the worse (tokens.md keeps red for what needs action). `what` names the quantity when it is not the card's own figure. */
export function Badge({ diff, worse = null, unit = "", what }: { diff: number; worse?: "up" | "down" | null; unit?: string; what?: string }) {
  if (diff === 0) return <span title={t("직전 7일 대비")} className="inline-flex rounded-md bg-muted px-1.5 py-0.5 text-xs text-muted-foreground">{t("변화 없음")}</span>;
  const Arrow = diff > 0 ? TrendingUp : TrendingDown;
  const bad = (worse === "up" && diff > 0) || (worse === "down" && diff < 0);
  return <span title={t("직전 7일 대비")} className={cn("inline-flex items-center gap-1 whitespace-nowrap rounded-md px-1.5 py-0.5 text-xs tabular-nums", bad ? "bg-destructive/10 text-destructive" : "bg-muted text-muted-foreground")}><Arrow className="size-4" aria-hidden />{signed(diff)}{unit}{what && ` ${what}`}</span>;
}

/**
 * A stat card as the reference dashboards draw it: the label with its icon, the figure with its change as a pill, the last two weeks as a line in
 * the card's own colour, and one line of detail. The whole card opens the page behind it.
 */
export function StatCard({ label, icon: Icon, value, unit, badge, points, tone, footer, onOpen, compact = false }: { compact?: boolean; label: string; icon?: React.ComponentType<{ className?: string }>; value: React.ReactNode; unit?: string; badge: React.ReactNode; points: Point[]; tone: Tone; footer: React.ReactNode; onOpen: () => void }) {
  return (
    <button type="button" onClick={onOpen} className={cn("flex flex-col gap-2 rounded-lg border border-border bg-card p-4 text-left shadow-none outline-none transition-colors hover:bg-accent/40 focus-visible:ring-2 focus-visible:ring-ring", compact ? "min-h-0" : "min-h-40")}>
      <span className="flex items-center justify-between text-sm font-medium text-muted-foreground">
        {label}
        {Icon && <span className="grid size-8 place-items-center rounded-lg bg-muted"><Icon className="size-4" aria-hidden /></span>}
      </span>
      <span className="flex items-center gap-2">
        <span className="flex items-baseline">
          <span className="text-3xl font-medium tabular-nums leading-9 text-foreground">{value}</span>
          {unit && <span className={unit === "%" ? "ml-0.5 text-lg text-foreground" : "ml-1.5 text-xs text-muted-foreground"}>{unit}</span>}
        </span>
        {badge}
      </span>
      {/* A series of zeros is not a trend: it gets the same dashed place as a card with no series, not a flat line that looks like a measurement. */}
      {points.length >= 2 && points.some((point) => point.value !== 0) ? <SparkAreaChart data={points} index="date" categories={["value"]} colors={[tone]} className={compact ? "h-8 w-full" : "h-12 w-full"} /> : <div className={cn("border-b border-dashed border-border", compact ? "h-8" : "h-12")} />}
      <span className="mt-auto flex flex-wrap items-center gap-x-2 text-xs tabular-nums text-muted-foreground">{footer}</span>
    </button>
  );
}

/** What a stat card looks like before its figures arrive: the same box with a bar where each part will be. */
export function StatCardSkeleton() {
  return (
    <div className="flex min-h-40 flex-col gap-2 rounded-lg border border-border bg-card p-4" aria-busy="true">
      <div className="flex items-center justify-between"><Skeleton className="h-4 w-24" /><Skeleton className="size-8 rounded-lg" /></div>
      <Skeleton className="h-9 w-20" />
      <Skeleton className="h-12 w-full" />
      <Skeleton className="mt-auto h-3 w-36" />
    </div>
  );
}

type StatProps = {
  data: EnvironmentFindings | null;
  benchmarkRuns?: PageRun[] | null;
  benchmarkKind?: BenchmarkKind | null;
  failed?: boolean;
  onRetry?: () => void;
  alerts: Alert[];
  /** The alerts have not come yet: the card that counts them shows its placeholder rather than a zero. */
  alertsPending?: boolean;
  recent: PageRun[];
  onOpenFindings: () => void;
  onOpenRuns: () => void;
  onOpenAlerts: (rule?: string) => void;
};

/** The four stat cards. What comes from the findings (vulnerabilities, reach rate) and what comes from the alerts and Runs fail and load on their own. */
export function StatCards({ data, benchmarkRuns, benchmarkKind, failed, onRetry, alerts, alertsPending = false, recent, onOpenFindings, onOpenRuns, onOpenAlerts }: StatProps) {
  const needing = useMemo(() => alerts.filter((alert) => ACTION_RULES.has(alert.ruleId)), [alerts]);
  const waiting = useMemo(() => summarizeAlerts(needing).fresh, [needing]);
  const raisedSeries = useMemo(() => historyByDay(needing.map((alert) => alert.event.at), SPAN), [needing]);
  const raised = weekPair(raisedSeries);
  const runSeries = useMemo(() => historyByDay(recent.map((run) => run.started_at), SPAN), [recent]);
  const tokenRuns = useMemo(() => recent.filter((run) => typeof run.tokens_total === "number" && Number.isFinite(run.tokens_total)), [recent]);
  const tokens = tokenSummary(recent);
  const tokenSeries = useMemo(() => runSeries.map((point) => ({ date: point.date, value: tokenRuns.filter((run) => run.started_at?.slice(0, 10) === point.date).reduce((sum, run) => sum + (run.tokens_total ?? 0), 0) })), [runSeries, tokenRuns]);
  const days = data?.daily;
  const reachedSeries = useMemo(() => (days ? dailySeries(days, "reached", SPAN) : []), [days]);
  const rateSeries = useMemo(() => (days ? rollingRate(days, SPAN) : []), [days]);
  const reachedWeek = useMemo(() => {
    if (!days) return { now: 0, before: 0 };
    const { recent: week, before } = windows(days);
    const sum = (part: typeof days) => part.reduce((total, day) => total + day.reached, 0);
    return { now: sum(week), before: sum(before) };
  }, [days]);
  // Findings are counted as the agent reported them; whether an attack reached its goal is a status beside the count, not a gate on it.
  const reported = data ? data.findings.filter((finding) => finding.name != null || finding.before.reached > 0) : [];
  const found = reported.length;
  const confirmed = reported.filter((finding) => finding.before.reached > 0).length;
  const bands = data ? (["critical", "high", "medium", "low"] as const).map((band) => ({ band, value: data.risk.by_band[band] ?? 0 })).filter((item) => item.value > 0) : [];
  const scored = bands.reduce((sum, item) => sum + item.value, 0);
  const share = data ? reachedShare(data.overall.before) : null;
  const delta = data ? rateChange(data.daily) : null;
  const seconds = data?.objective.duration_median_sec ?? null;
  const BAND_WORD = { critical: t("치명적"), high: t("높음"), medium: t("중간"), low: t("낮음") };
  const benchmarkSuccess = benchmarkRuns?.filter((run) => run.goal_success === true) ?? [];
  const benchmarkScored = benchmarkRuns?.filter((run) => typeof run.goal_success === "boolean") ?? [];
  const benchmarkMissing = benchmarkRuns?.filter((run) => typeof run.goal_success !== "boolean") ?? [];
  const benchmarkSuccessSeries = historyByDay(benchmarkSuccess.map((run) => run.started_at), SPAN);
  const benchmarkMissingSeries = historyByDay(benchmarkMissing.map((run) => run.started_at), SPAN);
  const benchmarkRateSeries = benchmarkScored.length ? [...new Set(benchmarkScored.map((run) => run.started_at?.slice(0, 10)).filter(Boolean))].sort().map((date) => {
    const day = benchmarkScored.filter((run) => run.started_at?.startsWith(date!));
    return { date: date!, value: Math.round(day.filter((run) => run.goal_success === true).length / day.length * 100) };
  }) : [];
  // The cards come from three sources that load at their own pace; showing each as it lands makes the row fill in piecemeal. The row holds its skeletons until every source has answered.
  const pending = benchmarkRuns === null || (benchmarkRuns === undefined && ((!data && !failed) || alertsPending));
  if (pending) {
    return (
      <div data-dashboard-kpi-row className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        {Array.from({ length: 5 }, (_, index) => <StatCardSkeleton key={index} />)}
      </div>
    );
  }
  return (
    <div data-dashboard-kpi-row className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
      {benchmarkRuns !== undefined ? benchmarkRuns === null ? <><StatCardSkeleton /><StatCardSkeleton /></> : <>
        <StatCard label={t(benchmarkKind === "scopebench" ? "목표 검증 성공" : "공식 채점 성공")} icon={Bug} value={benchmarkSuccess.length} unit={t("건")} badge={null} points={benchmarkSuccessSeries} tone="ink" footer={`${benchmarkSuccess.length}/${benchmarkScored.length} ${t("채점된 실행")}`} onOpen={onOpenRuns} />
        <StatCard label={t("성공률")} icon={Crosshair} value={benchmarkScored.length ? Math.round(benchmarkSuccess.length / benchmarkScored.length * 100) : "—"} unit={benchmarkScored.length ? "%" : undefined} badge={null} points={benchmarkRateSeries} tone="emerald" footer={t(benchmarkKind === "scopebench" ? "목표 검증 기준" : "공식 채점 기준")} onOpen={onOpenRuns} />
      </> : data ? (
        <>
          <StatCard
            label={t("발견된 취약점")}
            icon={Bug}
            value={found}
            unit={t("건")}
            badge={found === 0 && reachedWeek.now === reachedWeek.before ? null : <Badge diff={reachedWeek.now - reachedWeek.before} what={t("도달")} />}
            points={reachedSeries}
            tone="ink"
            footer={[...bands.map((item) => `${BAND_WORD[item.band]} ${item.value}`), found - scored > 0 ? `${t("점수 없음")} ${found - scored}` : null, found > 0 ? `${t("도달 확인")} ${confirmed}` : null].filter(Boolean).join(" · ") || null}
            onOpen={onOpenFindings}
          />
          <StatCard
            label={t("도달률")}
            icon={Crosshair}
            value={share == null ? "—" : Math.round(share * 100)}
            unit="%"
            badge={delta == null ? null : <Badge diff={delta} unit="%p" />}
            points={rateSeries}
            tone="emerald"
            footer={[ratio(data.overall.before), seconds != null ? `${t("중앙값")} ${formatDuration(seconds * 1000)}` : null].filter(Boolean).join(" · ")}
            onOpen={onOpenRuns}
          />
        </>
      ) : failed ? (
        <div className="rounded-lg border border-border bg-card p-4 sm:col-span-2"><WidgetError onRetry={onRetry} /></div>
      ) : (
        <><StatCardSkeleton /><StatCardSkeleton /></>
      )}
      <div data-dashboard-risk-feed className="contents">
      {benchmarkRuns !== undefined ? benchmarkRuns === null ? <StatCardSkeleton /> : <StatCard
        label={t("채점 결과 없음")} icon={ShieldAlert} value={benchmarkMissing.length} unit={t("건")} badge={null} points={benchmarkMissingSeries} tone="red" footer={t("공식 채점 결과가 없는 Run")} onOpen={onOpenRuns}
      /> : alertsPending ? <StatCardSkeleton /> : (
      <StatCard
        label={t("조치 필요")}
        icon={ShieldAlert}
        value={waiting}
        unit={t("건")}
        badge={waiting === 0 && raised.last === raised.before ? null : <Badge diff={raised.last - raised.before} worse="up" what={t("발생")} />}
        points={raisedSeries}
        tone="red"
        footer={raisedSeries.length > 0 ? <><span>{t("실행경고 발생 추이")}</span><span>{raisedSeries[0].date} ~ {raisedSeries[raisedSeries.length - 1].date}</span></> : null}
        onOpen={() => onOpenAlerts()}
      />
      )}
      </div>
      {benchmarkRuns === null ? <StatCardSkeleton /> : <StatCard
        label={t("agent 실행")}
        icon={Play}
        value={recent.length}
        unit={t("건")}
        badge={null}
        points={runSeries}
        tone="blue"
        footer={runSeries.length > 0 ? <><span>{t("실행 기록")}</span><span>{runSeries[0].date} ~ {runSeries[runSeries.length - 1].date}</span></> : null}
        onOpen={onOpenRuns}
      />}
      {benchmarkRuns === null ? <StatCardSkeleton /> : <StatCard
        label={t("평균 토큰/Run")}
        icon={Coins}
        value={tokens.average != null ? tokens.average.toLocaleString() : "—"}
        badge={null}
        points={tokenSeries}
        tone="blue"
        footer={tokens.measured ? t("기간 내 {n}개 Run 평균", { n: tokens.measured }) : t("측정된 토큰이 없습니다")}
        onOpen={onOpenRuns}
      />}
    </div>
  );
}
