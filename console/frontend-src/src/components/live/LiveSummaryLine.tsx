import { useEffect, useState } from "react";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { api } from "../../api/client";
import { LiveRunDetails } from "./LiveRunDetails";
import { coverageOf, decisionChips, endedOnReservation, INSTRUCTION_STATE, instructionWhy, outcomeOf, tokensOf, troubled, working, type Instruction, type OrchestrationView, type Tone } from "./orchestration";

const POLL_MS = 3000;
const num = (value: number | null | undefined) => (value == null ? "—" : Number(value).toLocaleString());

type Snapshot = { view: OrchestrationView; status: string | null; budget: number | null; instructions: Instruction[]; counts: Record<string, number>; proofs: number };

/** One state mark that does not rest on colour: filled for a result, hollow for a state that is still open. */
const Dot = ({ tone }: { tone: Tone }) => <span aria-hidden className={cn("mr-1.5 inline-block size-2 rounded-full border-[1.5px] border-foreground", tone === "ok" || tone === "bad" ? "bg-foreground" : "bg-transparent")} />;

/**
 * Under the live Run's header: how many Workers, what each is doing, Coverage, tokens against the budget, the policy decisions and
 * what became of the instructions the operator sent. Every figure is a stored field of the Run's own endpoints; the full tables are
 * in Run analysis.
 */
export function LiveSummaryLine({ runId, live }: { runId: string; live: boolean }) {
  const [snap, setSnap] = useState<Snapshot | null>(null);

  useEffect(() => {
    setSnap(null);
    let active = true;
    let timer: number | undefined;
    const load = async () => {
      const [view, control, usage, steered, trace] = await Promise.allSettled([api.getRunOrchestration(runId), api.getRunControl(runId), api.getUsage(runId), api.getRunInstructions(runId), api.getRunPolicyTrace(runId)]);
      if (!active) return;
      const ok = <T,>(result: PromiseSettledResult<T>) => (result.status === "fulfilled" ? result.value : null);
      const v = ok(view) as OrchestrationView | null;
      if (v?.available) {
        const tr = ok(trace) as { available?: boolean; counts?: Record<string, number>; items?: { safe_proof?: unknown }[] } | null;
        setSnap({
          view: v,
          status: (ok(control) as { status?: string } | null)?.status ?? null,
          budget: Number.isInteger((ok(usage) as { budget?: number } | null)?.budget) ? (ok(usage) as { budget: number }).budget : null,
          instructions: ((ok(steered) as { instructions?: Instruction[] } | null)?.instructions ?? []),
          counts: tr?.available ? tr.counts ?? {} : {},
          proofs: tr?.available ? (tr.items ?? []).filter((item) => item.safe_proof).length : 0,
        });
      } else setSnap(null);
      if (live) timer = window.setTimeout(() => void load(), POLL_MS);
    };
    void load();
    return () => { active = false; window.clearTimeout(timer); };
  }, [runId, live]);

  if (!snap) return <LiveRunDetails runId={runId} />;
  const { view, status, budget, instructions, counts, proofs } = snap;
  const [outcome, tone] = outcomeOf(view.termination, status);
  const [covered, total] = coverageOf(view);
  const workers = view.worker_count ?? view.workers?.length ?? 0;
  const doing = working(view);
  const activeCount = doing.items.length + doing.more;
  const usage = view.model_usage ?? {};
  const ledger = usage.budget_state;
  const chips = decisionChips(counts, proofs);
  const problems = troubled(instructions);
  const stateCounts = Object.keys(INSTRUCTION_STATE).filter((state) => instructions.some((item) => item.state === state)).map((state) => `${t(INSTRUCTION_STATE[state])} ${instructions.filter((item) => item.state === state).length}`);
  const muted = "text-muted-foreground";
  const row = "flex flex-wrap gap-x-4 gap-y-0.5";
  return (
    <>
    <div role="status" aria-label={t("실행 구성 요약")} className="flex shrink-0 flex-col gap-0.5 border-b border-border px-4 py-1.5 text-xs leading-normal">
      <div className={cn(row, "items-center tabular-nums")}>
        <span className={muted}>{t("실행 구성")}</span>
        <span>{activeCount ? t("Worker 실행 중 {n}/{m}", { n: activeCount, m: workers }) : t("Worker {n}개", { n: workers })}</span>
        <span><Dot tone={tone} />{t(outcome)}</span>
        <span>{total ? t("Coverage {n}/{m}", { n: covered, m: total }) : t("Coverage 항목 없음")}</span>
        <span>{t("토큰")} {num(tokensOf(view))}{budget ? ` / ${num(budget)}` : ""}</span>
        {endedOnReservation(ledger) && <span className={muted} title={t("모델 호출 전에 예약하는 양(요청 크기와 출력 여유)이 남은 예산 {n}을 넘어 호출하지 않고 종료했습니다. 예약량은 기록되지 않습니다", { n: num(ledger?.remaining) })}>{t("남은 예산이 다음 호출 예약량보다 작음")}</span>}
        <span className={muted}>{usage.cost_usd == null ? t("비용 측정되지 않음") : `${t("비용")} $${usage.cost_usd}${usage.cost_complete ? "" : ` ${t("(일부 호출만)")}`}`}</span>
      </div>
      {doing.items.length > 0 && <div className={cn(row, muted)}>
        <span>{t("지금")}</span>
        {doing.items.map((item) => <span key={item.worker} title={item.goal ?? ""}>{item.worker}: {item.intent}{item.methodology ? ` (${item.methodology})` : ""}</span>)}
        {doing.more > 0 && <span>{t("외 {n}개", { n: doing.more })}</span>}
      </div>}
      {chips.length > 0 && <div className={cn(row, muted)}>
        <span>{t("정책 판정")}</span>
        {chips.map((chip) => <span key={chip.kind} className={chip.kind === "awaiting_approval" ? "font-medium text-foreground" : undefined}>{t(chip.label)} {chip.n}</span>)}
      </div>}
      {instructions.length > 0 && <div className={cn(row, muted)}>
        <span>{t("지시 {n}건", { n: instructions.length })}</span>
        <span>{stateCounts.join(" · ")}</span>
        {problems.map((item) => {
          const text = String(item.text ?? "").replace(/\s+/g, " ");
          return <span key={item.id} title={item.text}>#{item.id} {t(INSTRUCTION_STATE[item.state] ?? item.state)} — {instructionWhy(item.reason, t)} ({text.slice(0, 36)}{text.length > 36 ? "…" : ""})</span>;
        })}
      </div>}
    </div>
    <LiveRunDetails runId={runId} waiting={counts.awaiting_approval} />
    </>
  );
}
