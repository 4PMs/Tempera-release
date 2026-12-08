import { useEffect, useState } from "react";
import { ChevronDown } from "@/components/ui/icons";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { api } from "../../api/client";
import { LiveRunDetailsBody } from "./LiveRunDetails";
import { coverageOf, decisionChips, endedOnReservation, INSTRUCTION_STATE, instructionWhy, outcomeOf, tokensOf, troubled, working, type Instruction, type OrchestrationView, type Tone } from "./orchestration";
import type { LiveIntent, LiveStatus } from "../../types/live";

const POLL_MS = 3000;
const num = (value: number | null | undefined) => (value == null ? "—" : Number(value).toLocaleString());
const seconds = (value: number | null | undefined) => {
  if (value == null || !Number.isFinite(Number(value))) return "—";
  const total = Math.max(0, Math.round(Number(value)));
  const minutes = Math.floor(total / 60);
  return minutes ? `${minutes}m ${total % 60}s` : `${total}s`;
};

type Snapshot = { view: OrchestrationView; status: string | null; budget: number | null; instructions: Instruction[]; counts: Record<string, number>; proofs: number };

/** One state mark that does not rest on colour: filled for a result, hollow for a state that is still open. */
const Dot = ({ tone }: { tone: Tone }) => <span aria-hidden className={cn("inline-block size-2 shrink-0 rounded-full border-[1.5px] border-foreground", tone === "ok" || tone === "bad" ? "bg-foreground" : "bg-transparent")} />;

/**
 * Under the live Run's header: one line, always — the goal's outcome and its tokens, nothing else — that opens into everything a
 * forensic read needs: who is doing what, Coverage, the policy's decisions, what became of the operator's own instructions, the
 * contract the Run started under, the full token ledger, and the independent verification. This replaces three things that used to
 * sit stacked above the composer (a permanently open contract card, an always-visible multi-row summary, and a separate detail
 * disclosure): one glance, one place to go deeper.
 */
export function LiveRunStatus({ runId, live, idle = false, status, usage: liveUsage }: { runId: string; live: boolean; idle?: boolean; status?: LiveStatus; usage?: Record<string, any> }) {
  const [snap, setSnap] = useState<Snapshot | null>(null);
  const [open, setOpen] = useState(false);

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

  // Orchestration not recorded for this Run (e.g. a benchmark worker): fall back to the cheap live-status fields for the one line, and skip the "지금" section — there is nothing to show there.
  const [outcome, tone] = idle ? (["대기", "none"] as const) : snap ? outcomeOf(snap.view.termination, snap.status) : outcomeOf(status?.termination_reason ? { reason: status.termination_reason } : null, status?.state ?? null);
  const tokensUsed = snap ? tokensOf(snap.view) : (status?.tokens_used ?? liveUsage?.total_tokens ?? null);
  const budget = snap ? snap.budget : (status?.token_budget ?? liveUsage?.budget ?? null);

  const view = snap?.view;
  const [covered, total] = view ? coverageOf(view) : [0, 0];
  const workers = view?.worker_count ?? view?.workers?.length ?? 0;
  const doing = view ? working(view) : { items: [], more: 0 };
  const activeCount = doing.items.length + doing.more;
  const ledger = view?.model_usage?.budget_state;
  const chips = snap ? decisionChips(snap.counts, snap.proofs) : [];
  const instructions = snap?.instructions ?? [];
  const liveState = status?.live;
  const liveIntent = (item: LiveIntent) => item.purpose || item.target || String(item.intent_id ?? item.node_id ?? "intent");
  const problems = troubled(instructions);
  const stateCounts = Object.keys(INSTRUCTION_STATE).filter((state) => instructions.some((item) => item.state === state)).map((state) => `${t(INSTRUCTION_STATE[state])} ${instructions.filter((item) => item.state === state).length}`);
  const muted = "text-muted-foreground";
  const row = "flex flex-wrap items-center gap-x-4 gap-y-0.5";

  return (
    <section aria-label={t("실행 상태")} className="shrink-0 border-b border-border text-xs leading-normal">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex w-full items-center gap-2 border-0 bg-transparent px-4 py-2 text-left shadow-none hover:bg-accent/50">
        <Dot tone={tone} /><span className="font-medium">{t(outcome)}</span>
        {!idle && <span className={cn(muted, "tabular-nums")}>{t("토큰")} {num(tokensUsed)}{budget ? ` / ${num(budget)}` : ""}</span>}
        <ChevronDown className={cn("ml-auto size-3.5 shrink-0 text-muted-foreground motion-safe:transition-transform", open && "rotate-180")} aria-hidden />
      </button>
      {open && (
        <div className="max-h-[42vh] overflow-auto px-4 pb-2 text-sm">
          <div className="space-y-2">
            {(status?.max_run_seconds != null || status?.elapsed_sec != null || status?.termination_reason) && <div className={cn(row, "tabular-nums text-muted-foreground")}>
              {status?.max_run_seconds != null && <span>{t("기한")} {seconds(status.max_run_seconds)}</span>}
              {status?.elapsed_sec != null && <span>{t("경과 / 남음")} {seconds(status.elapsed_sec)} / {seconds(status.remaining_sec)}</span>}
              {status?.termination_reason && <span>{t("중지 사유")} {status.termination_reason}</span>}
            </div>}
            {view && (
              <div className="border-t border-border/60 pt-2">
                <div className="mb-1 text-xs font-medium text-foreground">{t("실행 구성")}</div>
                <div className={row}>
                  <span>{activeCount ? t("Worker 실행 중 {n}/{m}", { n: activeCount, m: workers }) : t("Worker {n}개", { n: workers })}</span>
                  <span>{total ? t("Coverage {n}/{m}", { n: covered, m: total }) : t("Coverage 항목 없음")}</span>
                  {endedOnReservation(ledger) && <span title={t("모델 호출 전에 예약하는 양(요청 크기와 출력 여유)이 남은 예산 {n}을 넘어 호출하지 않고 종료했습니다. 예약량은 기록되지 않습니다", { n: num(ledger?.remaining) })}>{t("남은 예산이 다음 호출 예약량보다 작음")}</span>}
                </div>
              </div>
            )}
            {doing.items.length > 0 && <div className={cn("border-t border-border/60 pt-2", muted)}>
              <div className="mb-1 text-xs font-medium text-foreground">{t("지금")}</div>
              <div className={row}>
                {doing.items.map((item) => <span key={item.worker} title={item.goal ?? ""}>{item.worker}: {item.intent}{item.methodology ? ` (${item.methodology})` : ""}</span>)}
                {doing.more > 0 && <span>{t("외 {n}개", { n: doing.more })}</span>}
              </div>
            </div>}
            {liveState && (liveState.current_intents?.length || liveState.blockers?.length || liveState.next_intents?.length) ? <div className={cn("border-t border-border/60 pt-2", muted)}>
              <div className="mb-1 text-xs font-medium text-foreground">{t("Live 작업 상태")}</div>
              {liveState.current_intents?.length ? <div>{t("실행 중")}: {liveState.current_intents.map(liveIntent).join(" · ")}</div> : null}
              {liveState.blockers?.length ? <div>{t("차단")}: {liveState.blockers.map((item) => `${liveIntent(item)} (${item.reason ?? "blocked"})`).join(" · ")}</div> : null}
              {liveState.next_intents?.length ? <div>{t("다음")}: {liveState.next_intents.map(liveIntent).join(" · ")}</div> : null}
            </div> : null}
            {chips.length > 0 && <div className={cn("border-t border-border/60 pt-2", muted)}>
              <div className="mb-1 text-xs font-medium text-foreground">{t("정책 판정")}</div>
              <div className={row}>
                {chips.map((chip) => <span key={chip.kind} className={chip.kind === "awaiting_approval" ? "font-medium text-foreground" : undefined}>{t(chip.label)} {chip.n}</span>)}
              </div>
            </div>}
            {instructions.length > 0 && <div className={cn("border-t border-border/60 pt-2", muted)}>
              <div className="mb-1 text-xs font-medium text-foreground">{t("지시 {n}건", { n: instructions.length })}</div>
              <div className={row}>
                <span>{stateCounts.join(" · ")}</span>
                {problems.map((item) => {
                  const text = String(item.text ?? "").replace(/\s+/g, " ");
                  return <span key={item.id} title={item.text}>#{item.id} {t(INSTRUCTION_STATE[item.state] ?? item.state)} — {instructionWhy(item.reason, t)} ({text.slice(0, 36)}{text.length > 36 ? "…" : ""})</span>;
                })}
              </div>
            </div>}
          </div>
          <LiveRunDetailsBody runId={runId} open={open} />
        </div>
      )}
    </section>
  );
}
