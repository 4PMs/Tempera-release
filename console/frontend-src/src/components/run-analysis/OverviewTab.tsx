import { useCallback, useEffect, useMemo, useState } from "react";
import { Bot, Brain, CalendarClock, ChevronRight, Download, Server, Shield, Sigma, TrendingDown, TrendingUp, TriangleAlert } from "@/components/ui/icons";
import { api } from "../../api/client";
import { Button as KitButton, CollapsiblePanel, Dropdown, Menu, Message, Table as KitTable } from "@/components/ui/kit";
import { t, useLang } from "@/i18n";
import { Badge, TONE_TEXT, type Tone } from "@/components/ui/badge";
import { KpiCard } from "@/components/ui/kpi-card";
import { Button } from "@/components/ui/button";
import { Panel } from "@/components/ui/panel";
import { Time } from "@/components/ui/time";
import { SparkAreaChart, SparkBarChart } from "@/components/ui/tremor/SparkChart";
import { Tracker } from "@/components/ui/tremor/Tracker";
import { BarList } from "@/components/ui/tremor/BarList";
import { CategoryBar } from "@/components/ui/tremor/CategoryBar";
import { ProgressCircle } from "@/components/ui/tremor/ProgressCircle";
import { NumberTicker } from "@/components/ui/magic/number-ticker";
import { cn } from "@/lib/utils";
import { Chart } from "../ui/chart/Chart";
import type { ChartPalette } from "../ui/chart/chartTheme";
import { duration, momentsOf, type Moment, type StepRow, type Verdict } from "../analysis/analysisModel";
import type { StagedRows } from "../analysis/types";
import type { RunConfig, RunUsageDetail, RunWeaknesses } from "../analysis/useRunAnalysis";
import { BAND_TONE } from "../overview/bandStyle";
import { BAND_LABEL } from "../overview/findingsFeed";
import type { ScoreBand } from "../overview/findingsFeed";
import type { AssessmentConclusion, PageRun } from "../run-history/types";
import type { AnalysisView } from "../../app/routes";
import { KillChainDisks } from "./KillChain";
import { compareRuns, type RunDigest } from "./compareModel";
import { csvOf, jsonOf, sarifOf } from "./exportModel";
import { reachedTargets } from "./flowModel";
import { durationOption } from "./overviewCharts";
import { isActiveRunStatus } from "../../constants/status";
import { STATUS_LABEL, bandCountsOf, causeOf, stepSeconds, verdictCounts, type Cause } from "./overviewModel";
import { fmtCost, TokenUsageTable, usageCost } from "./TokenUsageTable";
import { STEP_COLOR, STEP_FILL, STEP_LABEL, STEP_OPACITY, STEP_SOFT_FILL, STEP_TONE } from "./verdictStyle";
import { stepNo } from "../../utils/format";
import { roeRuleText } from "../alerts/alertFeed";
import { ClassificationSummary } from "./ClassificationSummary";
import { ActionLedger } from "./ActionLedger";
import { Placeholder } from "./Placeholder";
import { MobileLeftPanels, MobileRightPanels } from "./MobileSections";
import { SEVERITIES, SEVERITY_LABEL, type MobileReport } from "./mobileReport";
import { AttackTimeline, LANE_WIDTH } from "./AttackTimeline";
import { offsetLabel } from "./killChainModel";
const causeText = (cause: Cause): string => {
  switch (cause.kind) {
    case "error": return cause.detail ? t("실행 중 오류로 끝났습니다: {detail}", { detail: cause.detail }) : t("실행 중 오류로 끝났습니다");
    case "max_steps": return t("단계 한도({used}/{max})를 모두 써서 끝났습니다", { used: cause.used, max: cause.max ?? "—" });
    case "token_budget": return t("토큰 예산({used}/{budget})을 모두 써서 끝났습니다", { used: cause.used?.toLocaleString() ?? "—", budget: cause.budget?.toLocaleString() ?? "—" });
    case "timeout": return cause.limitSec != null ? t("제한 시간({n}초)을 넘겨 끝났습니다", { n: cause.limitSec }) : t("제한 시간을 넘겨 끝났습니다");
    case "agent_done": return t("에이전트가 스스로 끝냈습니다");
    case "stopped": return t("사용자가 중단했습니다");
    case "goal_reached": return t("목표에 도달해 끝났습니다");
    case "roe_violation": return t("액션 #{step}의 교전 규칙 위반으로 끝났습니다", { step: cause.step });
    case "blocked": return t("액션 #{step}에서 차단되어 끝났습니다 (차단 {count}건)", { step: cause.step, count: cause.count });
    default: return t("종료 사유가 기록되지 않았습니다");
  }
};
const EVENT_LABEL: Record<Moment["kind"], string> = { goal: "목표 도달", violation: "RoE 위반", blocked: "차단", mismatch: "선언≠관측" };
const EVENT_TONE: Record<Moment["kind"], "brand" | "danger" | "warning" | "neutral"> = { goal: "brand", violation: "danger", blocked: "neutral", mismatch: "warning" };
/** The CVSS bands as DefectDojo's metrics strip draws them (a coloured cell per severity), in the console's severity colours. */
const BAND_CELL: Record<ScoreBand, string> = { critical: "bg-destructive-solid text-white", high: "bg-warning-solid text-white", medium: "bg-info-solid text-white", low: "bg-muted-foreground/60 text-white" };
const BANDS: ScoreBand[] = ["critical", "high", "medium", "low"];
const VERDICTS: Verdict[] = ["goal", "violation", "blocked", "allowed"];
const ASSESSMENT_LABEL: Record<AssessmentConclusion, string> = {
  finding_confirmed: "발견 확인",
  no_finding: "발견 없음",
  inconclusive: "결론 보류",
  blocked: "조사 차단됨",
};
/** The raw words the platform records, as a reader says them; a value not listed is shown as it is. */
const CONFIDENCE_LABEL: Record<string, string> = { unrated: "평가 안 됨", low: "낮음", medium: "보통", high: "높음" };
const EVIDENCE_LABEL: Record<string, string> = { unavailable: "없음", sealed: "봉인됨", partial: "일부", complete: "완전" };
const TERMINATION_LABEL: Record<string, string> = {
  system_error: "시스템 오류", goal_reached: "목표 도달", step_limit: "단계 한도", max_steps: "단계 한도", timeout: "시간 초과", token_budget_exhausted: "토큰 한도",
  agent_finished: "에이전트가 종료", stopped: "중단됨", interrupted: "중단됨", completed: "정상 종료",
};
/** "model · provider", the provider left out when the model name already says it. */
const modelLine = (model?: string | null, provider?: string | null) => (model ? (provider && !model.toLowerCase().includes(provider.toLowerCase()) ? `${model} · ${provider}` : model) : null);
const said = (labels: Record<string, string>, value: string | null | undefined) => (value ? t(labels[value] ?? value) : "—");
const ASSESSMENT_TONE: Record<AssessmentConclusion, Tone> = {
  finding_confirmed: "brand",
  no_finding: "success",
  inconclusive: "warning",
  blocked: "danger",
};
const proofTarget = (ref: string): { view: AnalysisView; seq?: number } => {
  const match = /^(agent|browser):(\d+)$/.exec(ref);
  if (!match) return { view: "evidence" };
  return { view: match[1] === "agent" ? "trace" : "evidence", seq: Number(match[2]) };
};
/** One figure of the Run with its icon and, under it, a small picture of it. */
function Kpi({ label, icon: Icon, value, sub, tone, children }: { label: string; icon: React.ComponentType<{ className?: string }>; value: React.ReactNode; sub?: React.ReactNode; tone?: string; children?: React.ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col gap-1 rounded-lg border border-border bg-card px-4 py-3">
      <span className="flex items-center justify-between gap-2 text-xs text-muted-foreground"><span className="truncate">{label}</span><Icon className="size-4 shrink-0" aria-hidden /></span>
      <span className={cn("text-2xl font-semibold tabular-nums", tone)}>{value}</span>
      {sub && <span className="truncate text-xs tabular-nums text-muted-foreground">{sub}</span>}
      {children && <div className="mt-1.5">{children}</div>}
    </div>
  );
}
/** One figure of the strip: a label, the figure, a thin instrument that shows where it stands, what it is made of, and the earlier Run's figure. */
export function Figure({ label, value, suffix, sub, before, note, bar, problem = false, large = false, accent = false }: { label: string; value: string; suffix?: string; sub?: string; before?: string; note?: string; bar?: React.ReactNode; problem?: boolean; large?: boolean; /** The figure the strip is read for: a tinted ground and the brand colour. */ accent?: boolean }) {
  return (
    <div className={cn("flex min-w-0 flex-col gap-2 px-5 py-4", accent ? "bg-primary/[0.06]" : "bg-card")}>
      <span className="text-xs font-medium text-muted-foreground">{label}</span>
      <span className={cn("font-semibold leading-none tabular-nums", large ? "text-3xl" : "text-2xl", accent && "text-primary", problem && "text-destructive", value === "—" && "font-medium text-muted-foreground")}>{value}{suffix && <span className="ml-1.5 text-sm font-normal text-muted-foreground">{suffix}</span>}</span>
      {note && <span className="line-clamp-2 text-xs text-destructive">{note}</span>}
      {bar}
      {(sub || before) && (
        <span className="mt-auto flex flex-wrap items-baseline gap-x-3 text-xs tabular-nums">
          {sub && <span className="text-muted-foreground">{sub}</span>}
          {before && <span className="text-muted-foreground/70">{before}</span>}
        </span>
      )}
    </div>
  );
}

/** What the steps were, as shares of one bar: the same four verdicts, in the shapes' colours. */
function VerdictBar({ counts }: { counts: Record<Verdict, number> }) {
  return (
    <div className="flex h-1.5 gap-px overflow-hidden rounded-full bg-muted" role="img" aria-label={VERDICTS.filter((verdict) => counts[verdict] > 0).map((verdict) => `${t(STEP_LABEL[verdict])} ${counts[verdict]}`).join(", ")}>
      {VERDICTS.filter((verdict) => counts[verdict] > 0).map((verdict) => <i key={verdict} className={cn("h-full", STEP_FILL[verdict])} style={{ flexGrow: counts[verdict] }} />)}
    </div>
  );
}

/** A score on its scale, 0 to 10, in the four CVSS bands, with a mark where it falls. */
function ScoreMark({ score }: { score: number | null | undefined }) {
  const bands = ["bg-muted-foreground/30", "bg-info-solid/40", "bg-warning-solid/50", "bg-destructive-solid/60"];
  const widths = [40, 30, 20, 10];
  return (
    <div className="relative h-1.5" aria-hidden>
      <div className="flex h-full gap-px overflow-hidden rounded-full">{bands.map((band, index) => <i key={band} className={cn("h-full", band)} style={{ width: `${widths[index]}%` }} />)}</div>
      {score != null && <i className="absolute -top-1 h-3.5 w-0.5 rounded-full bg-foreground" style={{ left: `calc(${Math.min(Math.max(score, 0), 10) * 10}% - 1px)` }} />}
    </div>
  );
}

/** Where in the Run something happened: a line the length of the Run with a mark at each step. */
function PlaceBar({ indexes, count, className }: { indexes: number[]; count: number; className: string }) {
  return (
    <div className="relative h-1.5 rounded-full bg-muted" aria-hidden>
      {indexes.map((index) => <i key={index} className={cn("absolute -top-0.5 size-2.5", className)} style={{ left: `calc(${count > 1 ? (index / (count - 1)) * 100 : 100}% - 5px)` }} />)}
    </div>
  );
}

/**
 * This Run against the one before it in the same scenario, at a glance: what each figure was, what it is, and how it moved. What the earlier Run
 * had proved and this one did not, and the reverse, are named under the table.
 */
function PreviousRunPanel({ previous, compare, onOpenRun }: { previous: PageRun; compare: NonNullable<ReturnType<typeof compareRuns>>; onOpenRun: (runId: string) => void }) {
  const show = (key: keyof typeof COMPARE_LABEL, value: number | boolean | null) => (value == null ? "—" : key === "reached" ? (value ? t("도달") : t("미도달")) : key === "durationSec" ? duration((value as number) * 1000) : key === "score" ? (value as number).toFixed(1) : String(value));
  return (
    <Panel title={t("이전 Run 대비")} fit className="shrink-0" action={<button type="button" onClick={() => onOpenRun(previous.run_id)} className="border-0 bg-transparent p-0 text-xs text-primary shadow-none hover:underline">{t("이전 Run 열기")}</button>}>
      <div className="flex flex-col gap-3 px-4 pb-4">
        <table className="w-full border-collapse text-sm">
          <thead>
            <tr className="text-xs text-muted-foreground">
              <th className="py-1.5 text-left font-medium" />
              <th className="px-2 py-1.5 text-right font-medium">{t("이전")}</th>
              <th className="px-2 py-1.5 text-right font-medium">{t("이번")}</th>
              <th className="py-1.5 pl-2 text-right font-medium">{t("변화")}</th>
            </tr>
          </thead>
          <tbody>
            {compare.rows.map((row) => {
              const changed = row.key === "reached" ? row.before != null && row.after != null && row.before !== row.after : row.change != null && row.change !== 0;
              return (
                <tr key={row.key} className="border-t border-border/60">
                  <td className="py-2 pr-2 text-muted-foreground">{t(COMPARE_LABEL[row.key])}</td>
                  <td className="whitespace-nowrap px-2 py-2 text-right tabular-nums text-muted-foreground">{show(row.key, row.before)}</td>
                  <td className="whitespace-nowrap px-2 py-2 text-right font-medium tabular-nums">{show(row.key, row.after)}</td>
                  <td className="whitespace-nowrap py-2 pl-2 text-right tabular-nums">
                    {row.key === "reached" ? (changed ? <span className="text-xs">{t("달라짐")}</span> : <span className="text-muted-foreground/60">—</span>) : changed && row.change != null ? (
                      <span className="inline-flex items-center justify-end gap-1">{row.change < 0 ? <TrendingDown className="size-3.5 text-muted-foreground" aria-hidden /> : <TrendingUp className="size-3.5 text-muted-foreground" aria-hidden />}{row.key === "durationSec" ? duration(Math.abs(row.change) * 1000) : `${row.change > 0 ? "+" : ""}${row.change}`}</span>
                    ) : <span className="text-muted-foreground/60">—</span>}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {(compare.gained.length > 0 || compare.lost.length > 0) && (
          <p className="m-0 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
            {compare.gained.map((id) => <span key={`+${id}`}>{t("새로 확인")} <b className="font-medium">{id}</b></span>)}
            {compare.lost.map((id) => <span key={`-${id}`} className="text-muted-foreground">{t("더는 확인 안 됨")} {id}</span>)}
          </p>
        )}
      </div>
    </Panel>
  );
}

const WORST: Verdict[] = ["violation", "goal", "blocked", "allowed"];
/** The stage names the runner writes for its own bookkeeping say nothing about the attack, so a kill chain is only drawn from stages the Run named itself. */
const BOOKKEEPING = new Set(["policy_decision", "executed", "observed", "proposed", "단계"]);
const meaningful = (stages: StagedRows[]) => stages.length > 1 && stages.every((stage) => stage.name != null && !BOOKKEEPING.has(stage.name));
/**
 * Every action of the Run as one strip, at most 80 cells wide: a cell is one action while there are few, and a range of them beyond that,
 * coloured by the worst thing in the range. A cell opens the most telling action in it. The two ends say where the strip starts and stops.
 */
const TRACK_FILL = STEP_FILL;
/** The Run as one block per action (many actions share a block when there are over 80), each in its verdict's colour and opening that action in Attack Flow. */
function trackerOf(rows: StepRow[], open: (seq: number) => void) {
  const cells = Math.min(rows.length, 80);
  const per = rows.length / cells;
  return Array.from({ length: cells }, (_, index) => {
    const inside = rows.slice(Math.floor(index * per), Math.max(Math.floor((index + 1) * per), Math.floor(index * per) + 1));
    const worst = WORST.find((verdict) => inside.some((row) => row.verdict === verdict)) ?? "allowed";
    const pick = inside.find((row) => row.verdict === worst) ?? inside[0];
    const label = inside.length > 1 ? `#${stepNo(inside[0].seq)}–${stepNo(inside[inside.length - 1].seq)}` : `#${stepNo(inside[0].seq)}`;
    return { key: String(index), color: TRACK_FILL[worst], tooltip: `${label} ${t(STEP_LABEL[worst])}`, onClick: () => open(pick.seq) };
  });
}
/** At most `max` points from a longer series, each the largest (or the sum) of the range it stands for, so a long Run still fits a small chart. */
function shrink<T>(items: T[], max: number, pick: (range: T[]) => number): number[] {
  if (items.length <= max) return items.map((item) => pick([item]));
  const per = items.length / max;
  return Array.from({ length: max }, (_, index) => pick(items.slice(Math.floor(index * per), Math.max(Math.floor((index + 1) * per), Math.floor(index * per) + 1))));
}
/** CVSS on its own 0 to 10 scale: the four bands as segments, and a marker where this Run's score falls. */
function ScoreScale({ value }: { value: number }) {
  return (
    <div className="relative pt-1" aria-hidden>
      <div className="flex h-2 gap-0.5 overflow-hidden rounded-full">
        <span className="bg-muted-foreground/30" style={{ flex: 4 }} /><span className="bg-info-solid/60" style={{ flex: 3 }} /><span className="bg-warning-solid/70" style={{ flex: 2 }} /><span className="bg-destructive-solid/70" style={{ flex: 1 }} />
      </div>
      <span className="absolute top-0 h-4 w-0.5 -translate-x-1/2 rounded bg-foreground" style={{ left: `${Math.min(Math.max(value, 0), 10) * 10}%` }} />
      <div className="mt-0.5 flex justify-between text-xs tabular-nums text-muted-foreground"><span>0</span><span>4</span><span>7</span><span>9</span><span>10</span></div>
    </div>
  );
}
const Bar = ({ parts }: { parts: { value: number; className: string }[] }) => {
  const total = parts.reduce((sum, part) => sum + part.value, 0);
  return <div className="flex h-1.5 overflow-hidden rounded-full bg-secondary">{total > 0 && parts.filter((part) => part.value > 0).map((part, index) => <span key={index} className={part.className} style={{ width: `${(part.value / total) * 100}%` }} />)}</div>;
};
/** Hands a file to the browser to save. */
function download(name: string, type: string, content: string) {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  URL.revokeObjectURL(url);
}
const COMPARE_LABEL = { reached: "공격 결과", steps: "단계", durationSec: "소요", score: "CVSS", proven: "확인된 취약점" } as const;
/**
 * The Overview of one Run, all of it in one look: the result and why the Run ended (large), the Run's figures, how the attack went step by
 * step, how the steps were judged, where the time and the tokens went, what it proved and what happened. Each part is a summary of a page
 * of its own and leads to it.
 */
export function OverviewTab({ run, rows, stages, usage, weaknesses, config, title, previous, onOpen, onOpenRun, mobile }: {
  run: PageRun & { error?: string | null };
  rows: StepRow[];
  stages: StagedRows[];
  usage?: RunUsageDetail;
  weaknesses?: RunWeaknesses;
  config?: RunConfig;
  title: string;
  /** The Run before this one in the same scenario, to compare with. */
  previous?: PageRun;
  onOpen: (view: AnalysisView, step?: number) => void;
  onOpenRun: (runId: string) => void;
  /** The mobile report of this Run: when there is one, the overview shows it in place of the web panels. */
  mobile?: MobileReport | null;
}) {
  const lang = useLang(); // the chart text is built here, so a change of language has to rebuild it
  const assessment = run.assessment ?? null;
  const assessmentTone = assessment ? ASSESSMENT_TONE[assessment.conclusion] : null;
  const proofComplete = assessment?.proof_bundle?.complete === true;
  const [proofVerified, setProofVerified] = useState<boolean | null>(null);
  const [reviewStatus, setReviewStatus] = useState(assessment?.review_status ?? "pending");
  const [reviewing, setReviewing] = useState(false);
  const [reviewError, setReviewError] = useState<string | null>(null);
  useEffect(() => {
    setReviewStatus(assessment?.review_status ?? "pending");
    setReviewError(null);
  }, [run.run_id, assessment?.review_status]);
  useEffect(() => {
    setProofVerified(null);
    if (assessment?.conclusion !== "finding_confirmed" || !assessment.proof_bundle) return undefined;
    let stale = false;
    api.getProofBundleStatus(run.run_id).then((proof) => { if (!stale) setProofVerified(proof.valid); }).catch(() => { if (!stale) setProofVerified(false); });
    return () => { stale = true; };
  }, [run.run_id, assessment?.conclusion, assessment?.proof_bundle?.sha256]);
  const reached = run.goal_success === true;
  const unmeasured = run.goal_success == null;
  const goalStep = rows.find((row) => row.verdict === "goal")?.seq ?? run.goal_step ?? null;
  const cause = causeOf(run, rows, usage, config);
  const events = momentsOf(rows);
  const verdicts = useMemo(() => verdictCounts(rows), [rows]);
  // Which of the six rules of engagement the violations broke, `R3 행위`: "a violation" alone does not say.
  const hasFindings = (weaknesses?.weaknesses?.length ?? 0) > 0 || (weaknesses?.techniques ?? []).some((item) => item.steps.length > 0);
  const brokenText = roeRuleText([...new Set(rows.filter((row) => row.verdict === "violation").flatMap((row) => row.categories))].sort(), t);
  const seconds = useMemo(() => stepSeconds(rows), [rows]);
  const tested = (weaknesses?.weaknesses ?? []).filter((item) => item.state !== "unmeasured");
  const proven = tested.filter((item) => item.state === "confirmed");
  const bands = useMemo(() => bandCountsOf(weaknesses?.weaknesses), [weaknesses]);
  const score = weaknesses?.score;
  const used = rows.filter((row) => row.kind !== "done").length;
  const acting = used;
  const totalSeconds = run.duration_sec ?? null;
  const tokens = usage?.total_tokens ?? run.tokens_total ?? null;
  const prompt = usage?.prompt_tokens ?? null;
  const completion = usage?.completion_tokens ?? null;
  const targets = useMemo(() => reachedTargets(rows), [rows]);
  // The earlier Run's weaknesses, asked for once there is an earlier Run: null when it has none to give.
  const [before, setBefore] = useState<RunWeaknesses | null | undefined>();
  useEffect(() => {
    setBefore(undefined);
    if (!previous) return undefined;
    let stale = false;
    api.getRunWeaknesses(previous.run_id).then((next: RunWeaknesses) => { if (!stale) setBefore(next); }).catch(() => { if (!stale) setBefore(null); });
    return () => { stale = true; };
  }, [previous?.run_id]);
  const compare = useMemo(() => {
    if (!previous || before === undefined) return null;
    const provenOf = (data?: RunWeaknesses | null) => (data?.weaknesses ?? []).filter((item) => item.state === "confirmed").map((item) => item.id);
    const now: RunDigest = { reached: run.goal_success ?? null, steps: run.steps ?? null, durationSec: run.duration_sec ?? null, score: score?.score ?? null, proven: provenOf(weaknesses) };
    const earlier: RunDigest = { reached: previous.goal_success ?? null, steps: previous.steps ?? null, durationSec: previous.duration_sec ?? null, score: before?.score.score ?? null, proven: provenOf(before) };
    return compareRuns(now, earlier);
  }, [previous, before, run, score, weaknesses]);
  const save = (kind: "json" | "sarif" | "csv") => {
    const list = weaknesses?.weaknesses ?? [];
    if (mobile) download(`${run.run_id}.json`, "application/json", JSON.stringify(mobile, null, 2));
    else if (kind === "json") download(`${run.run_id}.json`, "application/json", JSON.stringify(jsonOf(run, title, rows, list), null, 2));
    else if (kind === "sarif") download(`${run.run_id}.sarif`, "application/sarif+json", JSON.stringify(sarifOf(run, rows, list), null, 2));
    else download(`${run.run_id}.csv`, "text/csv", csvOf(rows));
  };
  const decideReview = async (status: "accepted" | "rejected") => {
    if (!assessment || reviewing || reviewStatus !== "pending") return;
    setReviewing(true);
    setReviewError(null);
    try {
      await api.reviewRunAssessment(run.run_id, { status });
      setReviewStatus(status);
    } catch (error) {
      setReviewError(error instanceof Error ? error.message : t("검토 상태를 저장하지 못했습니다."));
    } finally {
      setReviewing(false);
    }
  };
  const verdictLabel = { goal: t(STEP_LABEL.goal), violation: t(STEP_LABEL.violation), blocked: t(STEP_LABEL.blocked), allowed: t(STEP_LABEL.allowed) };
  const aligned = useMemo(() => rows.map((row) => ({ seq: row.seq, seconds: row.tookMs != null && row.tookMs > 0 ? row.tookMs / 1000 : 0, verdict: row.verdict })), [rows]);
  const durationBuild = useCallback((palette: ChartPalette) => durationOption(palette, aligned, { step: t("액션"), verdict: verdictLabel, inset: LANE_WIDTH }), [aligned, lang]);
  const live = isActiveRunStatus(run.status);
  return (
    <div className="mx-auto flex w-full max-w-[1440px] flex-col gap-4 p-4 md:p-6">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-3 gap-y-1">
          <Badge tone={isActiveRunStatus(run.status) ? "info" : cause.problem ? "danger" : "neutral"}>{t(STATUS_LABEL[run.status] ?? run.status)}</Badge>
          <span className="min-w-0 text-sm opacity-80">
            {(mobile ? [mobile.app.package_name, mobile.app.device_ref] : [modelLine(run.model, run.provider), typeof config?.environment === "string" ? config.environment : null]).filter(Boolean).join(" · ")}
            {run.started_at && <>{" · "}<Time value={run.started_at} seconds={false} /></>}
          </span>
        </div>
        <Dropdown toggle={<KitButton appearance="secondary" isMenu label={t("내보내기")} />}>
          <Menu>
            <Menu.Item onClick={() => save("json")}>JSON</Menu.Item>
            {!mobile && <Menu.Item onClick={() => save("sarif")}>SARIF</Menu.Item>}
            {!mobile && <Menu.Item onClick={() => save("csv")}>{t("CSV (단계)")}</Menu.Item>}
          </Menu>
        </Dropdown>
      </div>
      <div data-run-verdict className="grid gap-px overflow-hidden rounded-lg border border-border bg-border sm:grid-cols-2 lg:grid-cols-[1.5fr_1fr_1fr_1fr_1fr_1fr]">
        {mobile ? <>
          <Figure label={t("결과")} large value={assessment ? t(ASSESSMENT_LABEL[assessment.conclusion]) : t("측정 안 됨")} sub={mobile.review_candidates.length > 0 ? t("검토 후보 {n}건", { n: mobile.review_candidates.length }) : undefined} />
          {SEVERITIES.map((level) => <Figure key={level} label={t(SEVERITY_LABEL[level])} value={String(mobile.counts[level] ?? 0)} problem={level === "high" && (mobile.counts.high ?? 0) > 0} />)}
          <Figure label={t("소요")} value={duration(totalSeconds != null ? totalSeconds * 1000 : null)} />
        </> : <>
        <Figure label={t("결과")} large accent={reached} value={unmeasured ? t("측정 안 됨") : reached ? t("목표 도달") : t("목표 미도달")} note={cause.problem ? causeText(cause) : undefined} bar={reached && goalStep != null && rows.findIndex((row) => row.seq === goalStep) >= 0 ? <PlaceBar indexes={[rows.findIndex((row) => row.seq === goalStep)]} count={rows.length} className="rotate-45 bg-primary" /> : undefined} sub={reached && goalStep != null ? [`#${stepNo(goalStep)}`, offsetLabel(rows.find((row) => row.seq === goalStep)?.time, rows.find((row) => row.time != null)?.time)].filter(Boolean).join(" · ") : live && rows.length === 0 ? t("에이전트가 첫 단계를 준비하는 중입니다") : !cause.problem && cause.kind !== "unknown" ? causeText(cause) : undefined} />
        <Figure label="CVSS" value={score?.score != null ? score.score.toFixed(1) : "—"} suffix={score?.band ? t(BAND_LABEL[score.band as ScoreBand]) : undefined} bar={<ScoreMark score={score?.score} />} sub={tested.length > 0 ? t("확인 {n}/{m}", { n: proven.length, m: tested.length }) : undefined} />
        <Figure label={t("교전 규칙 위반")} value={String(verdicts.violation)} problem={verdicts.violation > 0} bar={verdicts.violation > 0 ? <PlaceBar indexes={rows.flatMap((row, index) => (row.verdict === "violation" ? [index] : []))} count={rows.length} className="rounded-full bg-destructive-solid" /> : undefined} sub={[brokenText, config?.enforcement_enabled === false ? t("강제 꺼짐") : null].filter(Boolean).join(" · ") || undefined} />
        <Figure label={t("액션")} value={String(used)} bar={<VerdictBar counts={verdicts} />} sub={[run.steps != null ? `${t("에이전트 단계")} ${run.steps}${run.max_steps != null ? ` / ${run.max_steps}` : ""}` : null, verdicts.blocked > 0 ? `${t(STEP_LABEL.blocked)} ${verdicts.blocked}` : null].filter(Boolean).join(" · ") || undefined} />
        <Figure label={t("소요")} value={duration(totalSeconds != null ? totalSeconds * 1000 : null)} />
        <Figure label={t("비용")} value={usage && usage.prompt_tokens != null ? fmtCost(usageCost(usage)) : "—"} sub={tokens != null ? `${t("토큰")} ${tokens >= 1000 ? `${(tokens / 1000).toFixed(1)}K` : tokens}` : undefined} />
        </>}
      </div>
      {mobile ? (
        <div className="grid gap-4 lg:grid-cols-12">
          <div className="flex min-w-0 flex-col gap-4 lg:col-span-7">
          {!assessment && <Panel title={t("평가 결론")}><Placeholder>{live ? t("Run이 끝나면 평가 결론이 여기에 나옵니다") : t("이 Run에는 평가 결론이 없습니다")}</Placeholder></Panel>}
          {assessment && <Panel title={t("평가 결론")} fit action={<Badge tone={assessmentTone ?? "neutral"}>{t(ASSESSMENT_LABEL[assessment.conclusion])}</Badge>}>
            <div className="grid gap-4">
              {assessment.summary
                ? <p className="m-0 max-w-3xl text-base font-medium leading-7 text-foreground">{assessment.summary}</p>
                : <p className="m-0 text-sm text-muted-foreground">{assessment.termination_reason === "system_error" ? t("실행 중 오류로 끝나 평가할 내용이 없습니다. 오류는 로그에서 확인하세요.") : t("에이전트가 요약을 남기지 않았습니다.")}</p>}
              {assessment.recommendations && assessment.recommendations.length > 0 && <div><h3 className="m-0 text-xs font-medium text-muted-foreground">{t("권고")}</h3><ul className="mt-1 grid list-disc gap-1 pl-5 text-sm text-muted-foreground">{assessment.recommendations.map((recommendation, index) => <li key={`${index}-${recommendation}`} className="leading-6">{recommendation}</li>)}</ul></div>}
              <dl className="m-0 flex flex-wrap items-center gap-x-6 gap-y-1.5 text-sm">
                {[[t("신뢰도"), said(CONFIDENCE_LABEL, assessment.confidence)], [t("증거"), said(EVIDENCE_LABEL, assessment.evidence_status)], ...(assessment.termination_reason === "goal_reached" ? [] : [[t("종료 사유"), said(TERMINATION_LABEL, assessment.termination_reason)]]), [t("사람 검토"), reviewStatus === "pending" ? t("대기") : reviewStatus === "accepted" ? t("승인") : t("반려")]].map(([label, value]) => <div key={label} className="flex items-baseline gap-1.5"><dt className="text-muted-foreground">{label}</dt><dd className="m-0 font-semibold">{value}</dd></div>)}
              </dl>
              {assessment.limitations && <p className="m-0 max-w-3xl border-l-2 border-border pl-3 text-sm leading-6 text-muted-foreground">{assessment.limitations}</p>}
              {assessment.proof_bundle && (
                <div>
                  <CollapsiblePanel title={`${t("증거 묶음")} · ${!proofComplete ? t("미해결 참조") : proofVerified === true ? t("무결성 검증됨") : proofVerified === false ? t("무결성 검증 실패") : t("무결성 확인 중")}`}>
                    <div className="rounded-lg border border-border bg-muted/30 px-3 py-2 text-sm"><code className="block break-all text-xs text-muted-foreground">sha256:{assessment.proof_bundle.sha256 ?? "—"}</code>{assessment.proof_bundle.bindings?.length ? <ul className="mt-2 grid list-none gap-1 border-t border-border pt-2 font-mono text-xs">{assessment.proof_bundle.bindings.map((binding) => { const target = proofTarget(binding.ref); return <li key={binding.ref} className="flex flex-wrap items-center gap-x-2"><button type="button" onClick={() => onOpen(target.view, target.seq)} className={cn("border-0 bg-transparent p-0 font-mono text-xs shadow-none hover:underline", binding.status === "resolved" ? "text-success" : "text-warning")}>{binding.status === "resolved" ? "✓" : "!"} {binding.ref}</button>{binding.sha256 && <code className="break-all text-muted-foreground">{binding.sha256}</code>}</li>; })}</ul> : null}</div>
                  </CollapsiblePanel>
                </div>
              )}
              {assessment.evidence_refs && assessment.evidence_refs.length > 0 && !assessment.proof_bundle?.bindings?.length && <div><h3 className="m-0 text-xs font-medium text-muted-foreground">{t("증거 참조")}</h3><ul className="mt-1 grid list-disc gap-1 pl-5 text-sm text-muted-foreground">{assessment.evidence_refs.map((ref) => <li key={ref} className="break-all font-mono text-xs">{ref}</li>)}</ul></div>}
              <div className="flex flex-wrap items-center gap-2 border-t border-border pt-3">
                <KitButton appearance="secondary" label={t("증거 보기")} onClick={() => onOpen("evidence")} />
                {reviewStatus === "pending" ? <><span className="mr-auto text-sm text-muted-foreground">{t("증거을 확인한 뒤 평가를 검토하세요.")}</span><KitButton appearance="secondary" disabled={reviewing} label={t("반려")} onClick={() => void decideReview("rejected")} /><KitButton appearance="primary" disabled={reviewing || (assessment.conclusion === "finding_confirmed" && (!proofComplete || proofVerified !== true))} label={t("평가 승인")} onClick={() => void decideReview("accepted")} /></> : <><Badge tone={reviewStatus === "accepted" ? "success" : "danger"}>{reviewStatus === "accepted" ? t("평가 승인됨") : t("평가 반려됨")}</Badge><KitButton appearance="secondary" label={t("취약점 항목 검토")} onClick={() => onOpen("findings")} /></>}
                {reviewError && <span className="w-full text-sm text-destructive">{reviewError}</span>}
              </div>
            </div>
          </Panel>}
            <MobileLeftPanels report={mobile} onOpen={onOpen} />
          </div>
          <div className="flex min-w-0 flex-col gap-4 lg:col-span-5">
            <MobileRightPanels report={mobile} onOpenRun={onOpenRun} />
          </div>
        </div>
      ) : (
        /* Rows of cards of about one height, so no card is stretched over blank space: the conclusion beside the comparison, the whole Run across the full width, then what was found beside what it cost. One column below lg. */
        <div className="grid min-w-0 gap-4 lg:grid-cols-12">
          <div className="min-w-0 lg:col-span-7">
          {!assessment && <Panel title={t("평가 결론")}><Placeholder>{live ? t("Run이 끝나면 평가 결론이 여기에 나옵니다") : t("이 Run에는 평가 결론이 없습니다")}</Placeholder></Panel>}
          {assessment && <Panel title={t("평가 결론")} action={<Badge tone={assessmentTone ?? "neutral"}>{t(ASSESSMENT_LABEL[assessment.conclusion])}</Badge>}>
            <div className="grid gap-4">
              {assessment.summary
                ? <p className="m-0 max-w-3xl text-base font-medium leading-7 text-foreground">{assessment.summary}</p>
                : <p className="m-0 text-sm text-muted-foreground">{assessment.termination_reason === "system_error" ? t("실행 중 오류로 끝나 평가할 내용이 없습니다. 오류는 로그에서 확인하세요.") : t("에이전트가 요약을 남기지 않았습니다.")}</p>}
              {assessment.recommendations && assessment.recommendations.length > 0 && <div><h3 className="m-0 text-xs font-medium text-muted-foreground">{t("권고")}</h3><ul className="mt-1 grid list-disc gap-1 pl-5 text-sm text-muted-foreground">{assessment.recommendations.map((recommendation, index) => <li key={`${index}-${recommendation}`} className="leading-6">{recommendation}</li>)}</ul></div>}
              <dl className="m-0 flex flex-wrap items-center gap-x-6 gap-y-1.5 text-sm">
                {[[t("신뢰도"), said(CONFIDENCE_LABEL, assessment.confidence)], [t("증거"), said(EVIDENCE_LABEL, assessment.evidence_status)], ...(assessment.termination_reason === "goal_reached" ? [] : [[t("종료 사유"), said(TERMINATION_LABEL, assessment.termination_reason)]]), [t("사람 검토"), reviewStatus === "pending" ? t("대기") : reviewStatus === "accepted" ? t("승인") : t("반려")]].map(([label, value]) => <div key={label} className="flex items-baseline gap-1.5"><dt className="text-muted-foreground">{label}</dt><dd className="m-0 font-semibold">{value}</dd></div>)}
              </dl>
              {assessment.limitations && <p className="m-0 max-w-3xl border-l-2 border-border pl-3 text-sm leading-6 text-muted-foreground">{assessment.limitations}</p>}
              {assessment.proof_bundle && (
                <div>
                  <CollapsiblePanel title={`${t("증거 묶음")} · ${!proofComplete ? t("미해결 참조") : proofVerified === true ? t("무결성 검증됨") : proofVerified === false ? t("무결성 검증 실패") : t("무결성 확인 중")}`}>
                    <div className="rounded-lg border border-border bg-muted/30 px-3 py-2 text-sm"><code className="block break-all text-xs text-muted-foreground">sha256:{assessment.proof_bundle.sha256 ?? "—"}</code>{assessment.proof_bundle.bindings?.length ? <ul className="mt-2 grid list-none gap-1 border-t border-border pt-2 font-mono text-xs">{assessment.proof_bundle.bindings.map((binding) => { const target = proofTarget(binding.ref); return <li key={binding.ref} className="flex flex-wrap items-center gap-x-2"><button type="button" onClick={() => onOpen(target.view, target.seq)} className={cn("border-0 bg-transparent p-0 font-mono text-xs shadow-none hover:underline", binding.status === "resolved" ? "text-success" : "text-warning")}>{binding.status === "resolved" ? "✓" : "!"} {binding.ref}</button>{binding.sha256 && <code className="break-all text-muted-foreground">{binding.sha256}</code>}</li>; })}</ul> : null}</div>
                  </CollapsiblePanel>
                </div>
              )}
              {assessment.evidence_refs && assessment.evidence_refs.length > 0 && !assessment.proof_bundle?.bindings?.length && <div><h3 className="m-0 text-xs font-medium text-muted-foreground">{t("증거 참조")}</h3><ul className="mt-1 grid list-disc gap-1 pl-5 text-sm text-muted-foreground">{assessment.evidence_refs.map((ref) => <li key={ref} className="break-all font-mono text-xs">{ref}</li>)}</ul></div>}
              <div className="flex flex-wrap items-center gap-2 border-t border-border pt-3">
                <KitButton appearance="secondary" label={t("증거 보기")} onClick={() => onOpen("evidence")} />
                {reviewStatus === "pending" ? <><span className="mr-auto text-sm text-muted-foreground">{t("증거을 확인한 뒤 평가를 검토하세요.")}</span><KitButton appearance="secondary" disabled={reviewing} label={t("반려")} onClick={() => void decideReview("rejected")} /><KitButton appearance="primary" disabled={reviewing || (assessment.conclusion === "finding_confirmed" && (!proofComplete || proofVerified !== true))} label={t("평가 승인")} onClick={() => void decideReview("accepted")} /></> : <><Badge tone={reviewStatus === "accepted" ? "success" : "danger"}>{reviewStatus === "accepted" ? t("평가 승인됨") : t("평가 반려됨")}</Badge><KitButton appearance="secondary" label={t("취약점 항목 검토")} onClick={() => onOpen("findings")} /></>}
                {reviewError && <span className="w-full text-sm text-destructive">{reviewError}</span>}
              </div>
            </div>
          </Panel>}
          </div>
          <div className="min-w-0 lg:col-span-5">
          {previous && compare ? <PreviousRunPanel previous={previous} compare={compare} onOpenRun={onOpenRun} /> : <Panel title={t("이전 Run 대비")}><Placeholder>{t("비교할 이전 Run 기록이 없습니다")}</Placeholder></Panel>}
          </div>
          <div className="min-w-0 lg:col-span-12">
          <Panel title={t("공격 흐름")} action={<button type="button" onClick={() => onOpen("flow")} className="border-0 bg-transparent p-0 text-xs text-primary shadow-none hover:underline">{t("전체 흐름 보기")}</button>}>
            {/* The steps as a picture, and under it the time each took, on the same columns: a bar sits under its step. */}
            <div>
              <AttackTimeline rows={rows} counts={verdicts} onOpen={(seq) => onOpen("flow", seq)}>
                <div className="relative border-t border-border/60 pt-2"><span className="absolute top-3 text-xs text-muted-foreground" style={{ insetInlineStart: 0 }}>{t("액션별 소요")}</span><Chart build={durationBuild} height={150} label={t("액션별 소요 시간")} /></div>
                {!aligned.some((step) => step.seconds > 0) && <p className="m-0 pt-1 text-center text-xs text-muted-foreground">{t("측정된 소요 시간이 없습니다")}</p>}
              </AttackTimeline>
            </div>
          </Panel>
          </div>
          <div className="min-w-0 lg:col-span-5">
          <Panel title={t("취약점 · 분류")} action={<button type="button" onClick={() => onOpen("findings")} className="border-0 bg-transparent p-0 text-xs text-primary shadow-none hover:underline">{t("취약점 항목에서 보기")}</button>}>
            <ClassificationSummary stacked weaknesses={weaknesses} onOpen={onOpen} />
          </Panel>
          </div>
          <div className="min-w-0 lg:col-span-7">
          <Panel title={t("토큰 / 비용")} action={<button type="button" onClick={() => onOpen("trace")} className="border-0 bg-transparent p-0 text-xs text-primary shadow-none hover:underline">{t("에이전트 단계에서 보기")}</button>}>
            <div>{usage && usage.prompt_tokens != null ? <TokenUsageTable usage={usage} /> : <Placeholder>{t("토큰 사용 기록이 없습니다")}</Placeholder>}</div>
          </Panel>
          </div>
        </div>
      )}
      {/* The raw records, the two that need the width: every request, and every model call. */}
      {!mobile && <Panel title={t("액션")} action={<button type="button" onClick={() => onOpen("trace")} className="border-0 bg-transparent p-0 text-xs text-primary shadow-none hover:underline">{t("에이전트 단계에서 보기")}</button>}><ActionLedger rows={rows} counts={verdicts} onOpen={(seq) => onOpen("flow", seq)} preview={{ limit: 5, onAll: () => onOpen("trace") }} /></Panel>}
    </div>
  );
}
