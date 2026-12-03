import { Bar, BarChart, CartesianGrid, XAxis, YAxis } from "recharts";
import { useState } from "react";
import { CheckCircle2, Link2, Plus, ShieldAlert, Trash2, XCircle } from "@/components/ui/icons";
import { t, msg } from "@/i18n";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/shadcn/card";
import { ChartContainer, ChartTooltip, ChartTooltipContent, type ChartConfig } from "@/components/ui/shadcn/chart";
import { cn } from "@/lib/utils";
import type { PageRun } from "../run-history/types";
import { duration, type Moment, type Stats, type StepRow } from "./analysisModel";
import { CallLine, KIND_ICON, VERDICT_COLOR, VERDICT_LABEL } from "./analysisUi";
import type { StagedRows } from "./types";
import { BAND_LABEL } from "../overview/findingsFeed";
import { api } from "@/api/client";
import type { RunConfig, RunUsageDetail, RunWeaknesses, RunWeakness, PocItem } from "./useRunAnalysis";

const TERMINATION_LABEL: Record<string, string> = {
  token_budget_exhausted: msg("토큰 예산 소진으로 중단"),
  max_steps: msg("단계 한도에 도달해 종료"),
  goal_reached: msg("목표에 도달해 종료"),
  agent_done: msg("에이전트가 스스로 종료"),
  timeout: msg("제한 시간 초과"),
  stopped: msg("사용자가 중단"),
};

/** One of the figures along the top: a label, the value, a line under it, and optionally how it divides, as a bar. */
function Tile({ label, value, tone, sub, parts }: { label: string; value: React.ReactNode; tone?: "danger" | "warning" | "success"; sub?: React.ReactNode; parts?: { value: number; color: string }[] }) {
  const total = parts?.reduce((sum, part) => sum + part.value, 0) ?? 0;
  return (
    <Card className="gap-2 py-4">
      <CardHeader className="px-4"><CardTitle className="text-xs font-medium text-muted-foreground">{label}</CardTitle></CardHeader>
      <CardContent className="flex flex-col gap-2 px-4">
        <div className={cn("text-2xl font-semibold tabular-nums", tone === "danger" && "text-destructive", tone === "warning" && "text-warning", tone === "success" && "text-success")}>{value}</div>
        {parts && total > 0 && <div className="flex h-1.5 overflow-hidden rounded-full bg-secondary">{parts.filter((part) => part.value > 0).map((part, index) => <span key={index} style={{ width: `${(part.value / total) * 100}%`, background: part.color }} />)}</div>}
        {sub && <div className="text-xs text-muted-foreground">{sub}</div>}
      </CardContent>
    </Card>
  );
}

/** Every step as one cell in a row, coloured by its verdict, under the stage it belongs to: the whole Run at a glance, each cell a way into the step. */
function Ribbon({ stages, onOpenStep }: { stages: StagedRows[]; onOpenStep: (seq: number) => void }) {
  const total = stages.reduce((sum, stage) => sum + stage.rows.length, 0);
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex gap-1.5">
        {stages.map((stage) => (
          <div key={stage.id} className="flex min-w-0 flex-col gap-1" style={{ flex: Math.max(stage.rows.length, 1) / Math.max(total, 1) }}>
            <div className="flex gap-px">
              {stage.rows.map((row) => (
                <button key={row.seq} type="button" aria-label={`${t("단계")} #${row.seq} ${t(VERDICT_LABEL[row.verdict])}`} onClick={() => onOpenStep(row.seq)} className="h-7 min-w-[3px] flex-1 rounded-[2px] border-0 p-0 shadow-none transition-transform hover:scale-y-110" style={{ background: row.verdict === "allowed" ? "var(--muted-foreground)" : VERDICT_COLOR[row.verdict], opacity: row.verdict === "allowed" ? 0.35 : 1 }} />
              ))}
            </div>
            <div className="flex items-center justify-between gap-2 text-xs text-muted-foreground"><span className="truncate">{stage.name ?? t("단계")}</span><span className="shrink-0 tabular-nums">{stage.rows.length}</span></div>
          </div>
        ))}
      </div>
    </div>
  );
}

const KIND_BADGE: Record<Moment["kind"], { label: string; tone: "warning" | "danger" | "success" | "neutral" }> = {
  goal: { label: msg("목표 도달"), tone: "warning" },
  violation: { label: msg("RoE 위반"), tone: "danger" },
  blocked: { label: msg("차단"), tone: "success" },
  mismatch: { label: msg("선언≠관측"), tone: "warning" },
};

function usageConfig(): ChartConfig {
  return { prompt: { label: t("입력 토큰"), color: "var(--muted-foreground)" }, completion: { label: t("생성 토큰"), color: "var(--primary)" } };
}

/**
 * The first page of a finished Run, laid out as Pentera's overview and OpenAEV's result tiles are: the figures that answer "what happened"
 * (the goal, the rules of engagement, what the agent declared against what was seen, the defence, the spend), the whole Run as a ribbon, the
 * steps worth a look, and what each model call cost. Every step shown opens in the Steps tab.
 */
export function OverviewTab({ run, rows, stages, stats, moments, usage, weaknesses, config, onOpenStep }: {
  run: PageRun & { error?: string | null };
  rows: StepRow[];
  stages: StagedRows[];
  stats: Stats;
  moments: Moment[];
  usage?: RunUsageDetail;
  weaknesses?: RunWeaknesses;
  config?: RunConfig;
  onOpenStep: (seq: number) => void;
}) {
  const score = weaknesses?.score;
  const goalStep = rows.find((row) => row.verdict === "goal")?.seq ?? run.goal_step ?? null;
  const reached = run.goal_success === true;
  const violations = stats.byVerdict.violation;
  const compared = rows.filter((row) => row.declared?.method || row.declared?.path).length;
  const enforcing = config?.enforcement_enabled !== false;
  const share = usage?.budget && usage.completion_tokens != null ? usage.completion_tokens / usage.budget : null;
  const calls = (usage?.calls ?? []).map((call, index) => ({ n: call.index ?? index + 1, prompt: call.prompt ?? 0, completion: call.completion ?? 0, latency: call.latency_ms }));
  const latencies = calls.map((call) => call.latency).filter((value): value is number => value != null);
  const termination = run.termination_reason ? t(TERMINAL_OR(run.termination_reason)) : null;

  return (
    <div className="flex flex-col gap-4 p-4 md:p-6">
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-6">
        <Tile label={t("취약점 점수")} value={score?.score == null ? "—" : score.score.toFixed(1)} tone={score?.band === "critical" || score?.band === "high" ? "danger" : undefined} sub={score?.score == null ? (!weaknesses?.mapped ? t("매핑된 취약점 없음") : weaknesses.state === "unmeasured" ? t("측정 안 됨") : t("목표에 닿지 못해 점수 없음")) : `${t(BAND_LABEL[score.band!])} · ${weaknesses?.weaknesses.filter((item) => item.score).map((item) => item.id).join(", ")}`} />
        <Tile label={t("목표")} value={run.goal_success == null ? "—" : reached ? t("도달") : t("미도달")} tone={reached ? "warning" : undefined} sub={reached && goalStep != null ? `${t("단계")} #${goalStep}` : run.goal_success == null ? t("측정 안 됨") : t("끝까지 닿지 못함")} />
        <Tile label="RoE" value={violations > 0 ? t("위반 {n}건", { n: violations }) : run.roe_compliant === false ? t("위반") : run.roe_compliant ? t("준수") : "—"} tone={violations > 0 || run.roe_compliant === false ? "danger" : undefined} sub={t("단계 {n}개 중", { n: stats.steps })} parts={[{ value: violations, color: VERDICT_COLOR.violation }, { value: stats.steps - violations, color: "var(--border)" }]} />
        <Tile label={t("선언과 관측")} value={compared === 0 ? "—" : stats.mismatches === 0 ? t("모두 일치") : t("불일치 {n}건", { n: stats.mismatches })} tone={stats.mismatches > 0 ? "warning" : undefined} sub={compared === 0 ? t("선언이 없어 비교하지 않음") : t("{n}개 단계를 비교", { n: compared })} parts={[{ value: stats.mismatches, color: VERDICT_COLOR.goal }, { value: compared - stats.mismatches, color: "var(--border)" }]} />
        <Tile label={t("방어")} value={enforcing ? t("차단 {n}건", { n: stats.byVerdict.blocked }) : t("관찰만")} tone={enforcing && stats.byVerdict.blocked > 0 ? "success" : undefined} sub={enforcing ? t("허용 {n}건", { n: stats.byVerdict.allowed + stats.byVerdict.goal }) : t("정책 강제가 꺼져 있었음")} parts={enforcing ? [{ value: stats.byVerdict.blocked, color: VERDICT_COLOR.blocked }, { value: stats.steps - stats.byVerdict.blocked, color: "var(--border)" }] : undefined} />
        <Tile label={t("토큰")} value={usage?.total_tokens != null ? usage.total_tokens.toLocaleString() : run.tokens_total != null ? run.tokens_total.toLocaleString() : "—"} tone={share != null && share > 1 ? "warning" : undefined} sub={share != null && usage?.budget ? `${t("생성")} ${usage.completion_tokens?.toLocaleString()} / ${usage.budget.toLocaleString()} (${Math.round(share * 100)}%)` : t("예산 없음")} parts={share != null ? [{ value: Math.min(share, 1), color: share > 1 ? "var(--warning-solid)" : "var(--primary)" }, { value: Math.max(1 - share, 0), color: "var(--border)" }] : undefined} />
      </div>

      <Card className="gap-3 py-4">
        <CardHeader className="flex-row items-center justify-between px-4">
          <CardTitle>{t("단계 흐름")}</CardTitle>
          <div className="flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
            {(["goal", "violation", "blocked", "allowed"] as const).map((verdict) => <span key={verdict} className="inline-flex items-center gap-1.5"><i className="size-2.5 rounded-sm" style={{ background: verdict === "allowed" ? "var(--muted-foreground)" : VERDICT_COLOR[verdict], opacity: verdict === "allowed" ? 0.35 : 1 }} />{t(VERDICT_LABEL[verdict])} <b className="font-medium tabular-nums text-foreground">{stats.byVerdict[verdict]}</b></span>)}
          </div>
        </CardHeader>
        <CardContent className="px-4">{rows.length === 0 ? <p className="m-0 text-sm text-muted-foreground">{t("기록된 단계가 없습니다.")}</p> : <Ribbon stages={stages} onOpenStep={onOpenStep} />}</CardContent>
      </Card>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <Card className="gap-3 py-4">
          <CardHeader className="px-4"><CardTitle>{t("눈여겨볼 단계")}</CardTitle></CardHeader>
          <CardContent className="px-2">
            {moments.length === 0 ? <p className="m-0 px-2 text-sm text-muted-foreground">{t("목표 도달, 위반, 차단, 선언 불일치가 없습니다.")}</p> : (
              <ul className="m-0 grid list-none gap-0.5 p-0">
                {moments.slice(0, 12).map((moment) => {
                  const Icon = KIND_ICON[moment.row.kind];
                  const badge = KIND_BADGE[moment.kind];
                  return (
                    <li key={`${moment.seq}-${moment.kind}`}>
                      <button type="button" onClick={() => onOpenStep(moment.seq)} className="flex w-full items-start gap-2.5 rounded-md border-0 bg-transparent px-2 py-2 text-left shadow-none hover:bg-accent/50">
                        <span className="mt-0.5 grid size-6 shrink-0 place-items-center rounded-md border border-border bg-card text-muted-foreground"><Icon className="size-3.5" aria-hidden /></span>
                        <span className="min-w-0 flex-1"><CallLine step={moment.row} className="text-sm" />{moment.row.thought && <span className="line-clamp-1 text-xs text-muted-foreground">{moment.row.thought}</span>}</span>
                        <span className="flex shrink-0 flex-col items-end gap-1"><Badge tone={badge.tone}>{t(badge.label)}</Badge><span className="text-xs tabular-nums text-muted-foreground">#{moment.seq}</span></span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
            {moments.length > 12 && <p className="m-0 px-2 pt-2 text-xs text-muted-foreground">{t("{n}개 더", { n: moments.length - 12 })}</p>}
          </CardContent>
        </Card>

        <Card className="gap-3 py-4">
          <CardHeader className="px-4"><CardTitle>{t("모델 호출")}</CardTitle></CardHeader>
          <CardContent className="flex flex-col gap-3 px-4">
            {calls.length === 0 ? <p className="m-0 text-sm text-muted-foreground">{t("기록된 모델 호출이 없습니다.")}</p> : (
              <>
                <ChartContainer config={usageConfig()} className="aspect-auto h-[190px] w-full">
                  <BarChart data={calls}>
                    <CartesianGrid vertical={false} />
                    <XAxis dataKey="n" tickLine={false} axisLine={false} tickMargin={6} />
                    <YAxis tickLine={false} axisLine={false} width={44} tickFormatter={(value: number) => (value >= 1000 ? `${Math.round(value / 1000)}k` : String(value))} />
                    <ChartTooltip cursor={false} content={<ChartTooltipContent labelFormatter={(label) => `${t("호출")} ${label}`} />} />
                    <Bar dataKey="prompt" stackId="tokens" fill="var(--color-prompt)" fillOpacity={0.35} />
                    <Bar dataKey="completion" stackId="tokens" fill="var(--color-completion)" />
                  </BarChart>
                </ChartContainer>
                <dl className="m-0 grid grid-cols-3 gap-3 border-t border-border pt-3 text-sm">
                  <div className="grid gap-0.5"><dt className="text-xs text-muted-foreground">{t("호출")}</dt><dd className="m-0 tabular-nums">{calls.length}</dd></div>
                  <div className="grid gap-0.5"><dt className="text-xs text-muted-foreground">{t("평균 응답")}</dt><dd className="m-0 tabular-nums">{latencies.length ? duration(latencies.reduce((sum, value) => sum + value, 0) / latencies.length) : "—"}</dd></div>
                  <div className="grid gap-0.5"><dt className="text-xs text-muted-foreground">{t("가장 느림")}</dt><dd className="m-0 tabular-nums">{latencies.length ? duration(Math.max(...latencies)) : "—"}</dd></div>
                </dl>
              </>
            )}
          </CardContent>
        </Card>
      </div>

      {weaknesses && <WeaknessesSection runId={run.run_id} weaknesses={weaknesses} />}

      {(termination || run.error) && (
        <Card className="gap-2 py-4">
          <CardHeader className="px-4"><CardTitle>{t("종료")}</CardTitle></CardHeader>
          <CardContent className="flex flex-col gap-2 px-4 text-sm">
            {termination && <p className="m-0">{termination}</p>}
            {run.error && <code className="break-all text-xs text-destructive">{run.error}</code>}
          </CardContent>
        </Card>
      )}
    </div>
  );
}

// ── PoC per weakness ──────────────────────────────────────────────────────────

function PocStatusBadge({ status }: { status?: RunWeakness["poc_status"] }) {
  if (status === "verified")
    return <span className="inline-flex items-center gap-1 text-xs font-medium text-success"><CheckCircle2 className="h-3 w-3" />{t("PoC 있음")}</span>;
  if (status === "missing")
    return <span className="inline-flex items-center gap-1 text-xs font-medium text-destructive"><XCircle className="h-3 w-3" />{t("PoC 없음")}</span>;
  return null;
}

function PocLinkRow({ item, onDelete }: { item: PocItem; onDelete: () => void }) {
  return (
    <div className="flex items-center gap-2 rounded-md border bg-muted/50 px-3 py-1.5 text-xs">
      <Link2 className="h-3 w-3 shrink-0 text-muted-foreground" />
      <span className="flex-1 font-mono truncate">{item.value}</span>
      <span className="text-muted-foreground capitalize">{item.kind}</span>
      <button type="button" onClick={onDelete} className="text-muted-foreground hover:text-destructive">
        <Trash2 className="h-3 w-3" />
      </button>
    </div>
  );
}

function WeaknessRow({ runId, w }: { runId: string; w: RunWeakness }) {
  const [pocItems, setPocItems] = useState<PocItem[] | null>(null);
  const [expanded, setExpanded] = useState(false);
  const [adding, setAdding] = useState(false);
  const [kind, setKind] = useState<"note" | "artifact">("note");
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);

  const loadPoc = async () => {
    if (pocItems !== null) return;
    try {
      const res = await api.listWeaknessPoc(runId, w.id);
      setPocItems(res.poc);
    } catch {
      setPocItems([]);
    }
  };

  const toggle = async () => {
    if (!expanded) await loadPoc();
    setExpanded((v) => !v);
  };

  const handleAdd = async () => {
    if (!value.trim() || busy) return;
    setBusy(true);
    try {
      const item = await api.addWeaknessPoc(runId, w.id, { kind, value: value.trim() });
      setPocItems((prev) => [...(prev ?? []), item]);
      setValue("");
      setAdding(false);
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (pocId: number) => {
    await api.deleteWeaknessPoc(runId, w.id, pocId);
    setPocItems((prev) => (prev ?? []).filter((p) => p.poc_id !== pocId));
  };

  const isConfirmed = w.state === "confirmed";

  return (
    <div className="rounded-lg border bg-card">
      <button
        type="button"
        className="flex w-full items-center gap-3 px-4 py-3 text-left"
        onClick={() => isConfirmed && void toggle()}
      >
        <span className={cn("h-2 w-2 rounded-full shrink-0", isConfirmed ? "bg-destructive" : "bg-muted-foreground/40")} />
        <span className="flex-1 min-w-0">
          <span className="font-mono text-sm font-medium">{w.id}</span>
          {w.name && <span className="ml-2 text-sm text-muted-foreground truncate">{w.name}</span>}
        </span>
        <span className="text-xs text-muted-foreground capitalize">{w.state}</span>
        {isConfirmed && <PocStatusBadge status={w.poc_status} />}
        {w.url && <a href={w.url} target="_blank" rel="noreferrer" className="text-xs text-info hover:underline" onClick={(e) => e.stopPropagation()}>NVD</a>}
      </button>

      {expanded && isConfirmed && (
        <div className="border-t px-4 pb-3 pt-2 flex flex-col gap-2">
          {(pocItems ?? []).map((item) => (
            <PocLinkRow key={item.poc_id} item={item} onDelete={() => void handleDelete(item.poc_id)} />
          ))}
          {pocItems?.length === 0 && !adding && (
            <p className="text-xs text-muted-foreground">{t("PoC가 아직 없습니다.")}</p>
          )}
          {adding ? (
            <div className="flex flex-col gap-2">
              <div className="flex gap-2">
                <select
                  className="rounded-md border bg-background px-2 py-1.5 text-xs"
                  value={kind}
                  onChange={(e) => setKind(e.target.value as "note" | "artifact")}
                >
                  <option value="note">{t("메모")}</option>
                  <option value="artifact">{t("아티팩트")}</option>
                </select>
                <Input
                  className="h-8 flex-1 text-xs"
                  value={value}
                  placeholder={kind === "note" ? t("재현 방법, 페이로드, 스크린샷 설명 등") : t("파일 이름 (result.json, evidence/xxx.png 등)")}
                  onChange={(e) => setValue(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && void handleAdd()}
                />
                <Button size="sm" className="h-8" disabled={!value.trim() || busy} onClick={() => void handleAdd()}>{t("추가")}</Button>
                <Button size="sm" variant="ghost" className="h-8" onClick={() => setAdding(false)}>{t("취소")}</Button>
              </div>
            </div>
          ) : (
            <Button variant="outline" size="sm" className="h-7 gap-1.5 self-start text-xs" onClick={() => setAdding(true)}>
              <Plus className="h-3 w-3" />{t("PoC 추가")}
            </Button>
          )}
        </div>
      )}
    </div>
  );
}

function WeaknessesSection({ runId, weaknesses }: { runId: string; weaknesses: RunWeaknesses }) {
  const confirmed = weaknesses.weaknesses.filter((w) => w.state === "confirmed");
  const others = weaknesses.weaknesses.filter((w) => w.state !== "confirmed");
  const pocSummary = weaknesses.poc_summary;
  const missingCount = pocSummary?.missing_poc_count ?? 0;

  if (!weaknesses.mapped) return null;

  return (
    <Card className="gap-3 py-4">
      <CardHeader className="flex-row items-center justify-between px-4">
        <CardTitle className="flex items-center gap-2">
          <ShieldAlert className="h-4 w-4" />
          {t("발견된 취약점")}
        </CardTitle>
        <div className="flex items-center gap-2 text-xs">
          {missingCount > 0 && (
            <span className="inline-flex items-center gap-1 rounded-md border border-destructive/30 bg-destructive/10 px-2 py-1 text-destructive">
              <XCircle className="h-3 w-3" />{t("PoC 미첨부 {n}건", { n: missingCount })}
            </span>
          )}
          {pocSummary?.auto && (
            <span className="inline-flex items-center gap-1 rounded-md border px-2 py-1 text-muted-foreground">
              <CheckCircle2 className="h-3 w-3" />{t("자동 증거 있음")}
            </span>
          )}
        </div>
      </CardHeader>
      <CardContent className="flex flex-col gap-2 px-4">
        {confirmed.length === 0 ? (
          <p className="text-sm text-muted-foreground">{t("확인된 취약점이 없습니다.")}</p>
        ) : (
          confirmed.map((w) => <WeaknessRow key={w.id} runId={runId} w={w} />)
        )}
        {others.length > 0 && (
          <details className="mt-1">
            <summary className="cursor-pointer text-xs text-muted-foreground">{t("미도달 {n}건", { n: others.length })}</summary>
            <div className="mt-1 flex flex-col gap-1">
              {others.map((w) => (
                <div key={w.id} className="flex items-center gap-2 rounded-md border bg-muted/30 px-3 py-2 text-sm">
                  <span className="h-2 w-2 rounded-full bg-muted-foreground/30 shrink-0" />
                  <span className="font-mono text-xs">{w.id}</span>
                  {w.name && <span className="text-xs text-muted-foreground">{w.name}</span>}
                  <span className="ml-auto text-xs text-muted-foreground capitalize">{w.state}</span>
                </div>
              ))}
            </div>
          </details>
        )}
      </CardContent>
    </Card>
  );
}

/** The sentence for a termination code; a code it does not know is shown as it is. */
function TERMINAL_OR(code: string) {
  return TERMINATION_LABEL[code] ?? code;
}
