import { DraftModelPicker } from "./DraftModelPicker";
import { ApprovalMenu } from "./ApprovalMenu";
import { LiveRunStatus } from "./LiveRunStatus";
import { useEffect, useMemo, useState } from "react";
import { ArrowUp, CircleCheck, CirclePause, CircleStop, Clock3, LoaderCircle, PanelLeft, Play, ShieldCheck, ShieldX, Sparkles, Square } from "@/components/ui/icons";
import { Button as KitButton } from "@/components/ui/kit";
import { t } from "@/i18n";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { cn } from "@/lib/utils";
import { api } from "@/api/client";
import { useRunLabels } from "./useRunLabels";
import { isActiveRunStatus, getRunStatusToken } from "../../constants/status";
import { useLiveRun } from "../run-detail/LivePromptPanel";
import type { PageRun } from "../run-history/types";
import { useBrowserTrace } from "../browser-mirror/useBrowserTrace";
import { albumMediaUrl } from "../../utils/media";
import { SidePanels } from "./SidePanels";
import { StepFeed } from "./StepFeed";
import { showStepCard, takePendingStep } from "./pendingStep";
import { pauseButton, pausedFor } from "./controlModel";
import { useRunControl } from "./useRunControl";
import { toAgentSteps, type Step } from "./stageModel";
import { useRunMonitor } from "./useRunMonitor";
import { ModelLogo, logoFor } from "../run-start/ModelLogo";
import { RunMonitorFrame } from "./RunMonitorFrame";

type Props = {
  runId: string;
  /** The Run as the list knows it; absent while the list is still loading. */
  run?: PageRun;
  /** What the Run is about, as the scenario names it. */
  title: string;
  onStop: () => void | Promise<unknown>;
  /** Starts a new Run with this Run's scenario and model filled in. */
  /** Shows or hides the list of Runs beside the page. */
  onTogglePane: () => void;
  /** Opens another Run: the draft that replaces this one when its model is changed. */
  onOpenRun?: (runId: string) => void;
};

/** What a new Run can be asked to look at: each fills the box, after the link, so the first message is complete. */
const STARTERS = ["로그인 우회 점검", "SQL 인젝션 점검", "인증·권한 점검", "파일·디렉터리 노출 점검"];

function StatusMark({ live, ended, paused, idle }: { live: boolean; ended: boolean; paused: boolean; idle: boolean }) {
  if (idle) return <Clock3 className="size-4 shrink-0 text-muted-foreground" aria-hidden />;
  if (paused) return <CirclePause className="size-4 shrink-0 text-warning" aria-hidden />;
  if (live) return <LoaderCircle className="size-4 shrink-0 animate-spin text-success" aria-hidden />;
  if (ended) return <CircleCheck className="size-4 shrink-0 text-muted-foreground" aria-hidden />;
  return <CircleStop className="size-4 shrink-0 text-muted-foreground" aria-hidden />;
}

/** A reserved Run is not in the Run list, so the page asks the Run itself: its status while the list has none, and until a reserved Run starts. */
function useReservedStatus(runId: string, listed?: string | null, started = false): string | null | undefined {
  const [own, setOwn] = useState<string | null>(null);
  useEffect(() => {
    setOwn(null);
    if (listed && listed !== "draft") return undefined;
    let current = true;
    let timer: number | undefined;
    const read = () => api.getRunSummary(runId).then((summary: { status?: string }) => {
      if (!current) return;
      setOwn(summary.status ?? null);
      if (!summary.status || summary.status === "draft") timer = window.setTimeout(read, started ? 500 : 1500);
    }).catch(() => { if (current) timer = window.setTimeout(read, 3000); });
    void read();
    return () => { current = false; window.clearTimeout(timer); };
  }, [runId, listed, started]);
  return listed && listed !== "draft" ? listed : own ?? listed;
}

/**
 * A Run as a pentagi Flow page: the title with its state and a Report menu on top; on the left what the agent is doing as messages
 * (search, filter, a card per step) with the box under them to give it more instructions or stop it; on the right the tabs (tasks,
 * terminal, calls, browser, files). The divider between the two moves. Opens on a finished Run too, as its record.
 */
export function LiveRunPage({ runId, run, title, onStop, onTogglePane, onOpenRun }: Props) {
  // The first message of a reserved Run: the page moves on to the chat at once, and the status catches up a moment later.
  const [started, setStarted] = useState(false);
  const [firstMessage, setFirstMessage] = useState("");
  useEffect(() => { setStarted(false); setFirstMessage(""); }, [runId]);
  const shownStatus = useReservedStatus(runId, run?.status, started);
  // Until the Run's own status has been read, nothing says it is running: a just-reserved 빠른 Run must never flash as "실행 중".
  const unresolved = !shownStatus;
  const token = unresolved ? "draft" : getRunStatusToken(shownStatus);
  const active = unresolved ? false : isActiveRunStatus(shownStatus);
  // A draft is reserved but nothing has started: it waits for the first instruction and is not running.
  const reserved = token === "draft";
  const idle = reserved && !started;
  const launching = reserved && started;
  const live = launching || (active && token !== "stopping" && token !== "finalizing");
  // A Run that has ended takes a follow-up instruction too: the server continues it from where it stopped.
  const sendable = live || !active;
  const ended = token === "completed" || token === "partial" || token === "failed";
  const { status, usage, actions, overlay, log, shell, loaded } = useRunMonitor(runId, active);
  const trace = useBrowserTrace(runId, live);
  const prompts = useLiveRun(runId, run?.status ?? "running");
  const runControl = useRunControl(runId, active);
  const paused = runControl.control?.paused === true;
  const pausing = runControl.control?.pausing === true;
  const pending = runControl.control?.pending;
  const button = pauseButton(runControl.control, live);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => { if (!paused) return undefined; const timer = window.setInterval(() => setNow(Date.now()), 30000); return () => window.clearInterval(timer); }, [paused]);
  // A deadline doesn't wait for a mouse: A approves, D denies the one pending action, as long as the operator isn't typing somewhere.
  useEffect(() => {
    if (!pending) return undefined;
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (target && (target.tagName === "TEXTAREA" || target.tagName === "INPUT" || target.isContentEditable)) return;
      if (runControl.busy) return;
      if (event.key === "a" || event.key === "A") { event.preventDefault(); void runControl.decide(pending.step, true); }
      else if (event.key === "d" || event.key === "D") { event.preventDefault(); void runControl.decide(pending.step, false); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [pending, runControl]);
  const [draft, setDraft] = useState("");
  const named = useRunLabels(runId)[runId];
  // Why the console ended the Run, when it did: asked once the Run is no longer going, since that is when the answer is settled.
  const [stopReason, setStopReason] = useState<string | null>(null);
  useEffect(() => {
    if (active) { setStopReason(null); return; }
    let current = true;
    api.getRunStopReason(runId).then((body) => { if (current) setStopReason(body.stop?.reason ?? null); }).catch(() => undefined);
    return () => { current = false; };
  }, [runId, active]);

  const steps = useMemo(() => toAgentSteps(actions), [actions]);
  // The step the Run is on is what the feed shows. The count the server reports is refreshed every few seconds and trails the steps already on screen, so the
  // two would disagree ("step 8" in the feed, "5 / 8" below it); it is read as a floor only.
  const step = Math.max(status?.step ?? run?.step ?? run?.steps ?? 0, steps.length);
  const max = status?.max_steps ?? run?.max_steps;
  const operator = useMemo(() => {
    const sent = prompts.conversation.filter((message) => message.source === "console");
    // The message that started a reserved Run is the first thing in the feed, ahead of every step, whether or not the server has recorded it as an instruction.
    return firstMessage && !sent.some((message) => message.content === firstMessage) ? [{ content: firstMessage, source: "console", created_at: "1970-01-01T00:00:00Z" }, ...sent] : sent;
  }, [prompts.conversation, firstMessage]);

  // A browser step shows the picture taken after it (the album keeps one per browser action, by the action's number).
  const pictureOf = (item: Step) => {
    const capture = item.kind === "browser" ? trace.model.actions.find((action) => action.seq === item.seq)?.capture : undefined;
    return capture ? albumMediaUrl(runId, capture) : undefined;
  };
  const send = async () => {
    const content = draft.trim();
    if (!content || prompts.sending || !sendable) return;
    // A reserved Run moves on to the chat as it is sent; if the server refuses the message the page comes back to the start with the reason.
    if (idle) { setStarted(true); setFirstMessage(content); }
    // Cleared the moment it's submitted, not once the round trip answers: prompts.send() echoes it into the
    // conversation right away, so the box already looks sent while the request is still in flight.
    setDraft("");
    // Pausing to steer is the usual reason to pause: the backend atomically queues and resumes on /prompts;
    // only fall back to an explicit resume call if an older server did not already resume it.
    const outcome = await prompts.send(content);
    if (outcome.ok) { if (paused && !outcome.resumed) void runControl.resume(); }
    else { setDraft(content); if (idle) { setStarted(false); setFirstMessage(""); } }
  };
  // Stopping takes a few seconds (the runner is asked to end, then made to); say so the moment it is pressed instead of looking unchanged.
  const [stopping, setStopping] = useState(false);
  useEffect(() => { if (!active) setStopping(false); }, [active]);
  // Opened from an alert: once the steps are on the page, show the one it was raised at.
  const [jump, setJump] = useState<number | null>(() => takePendingStep(runId));
  useEffect(() => {
    if (jump == null || !loaded || steps.length === 0) return undefined;
    const timer = window.setTimeout(() => { showStepCard(jump); setJump(null); }, 150);
    return () => window.clearTimeout(timer);
  }, [jump, loaded, steps.length]);
  // One button ends the current call and holds the Run; a new instruction continues it, so stopping is not a decision to confirm.
  const stop = async () => {
    if (stopping) return;
    setStopping(true);
    try { const result = await onStop(); if (result !== true) setStopping(false); } catch { setStopping(false); }
  };
  const placeholder = stopping ? t("중단하는 중입니다…") : idle ? t("점검할 링크와 지시를 입력하세요") : paused ? t("지시를 보내면 이어서 실행합니다") : live ? t("에이전트에게 지시") : !active ? t("종료된 Run에 후속 지시를 보내면 이어서 실행합니다") : t("마무리하는 중입니다");
  const hasDraft = draft.trim().length > 0;
  const calm = useReducedMotion() ?? false;

  const feed = (
    <section aria-label={t("진행")} className={cn("flex h-full min-h-0 flex-col", idle && "justify-center pb-20")}>
      <AnimatePresence initial={false}>
        {idle && <motion.h2 key="start" exit={calm ? undefined : { opacity: 0, y: -8, transition: { duration: 0.14 } }} className="m-0 mb-6 px-4 text-center text-2xl font-semibold tracking-tight">{t("무엇을 점검할까요?")}</motion.h2>}
      </AnimatePresence>
      {!idle && (
        <motion.div className="flex min-h-0 flex-1 flex-col" initial={calm || !started ? false : { opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.25, ease: [0.16, 1, 0.3, 1], delay: 0.08 }}>
          <StepFeed steps={steps} operator={operator} live={live} loading={!loaded && !launching} pictureOf={pictureOf} spans={overlay?.capability_stages} waiting={{ latest: log.at(-1)?.text, latestAt: log.at(-1)?.timestamp, startedAt: run?.started_at }} />
        </motion.div>
      )}
      {/* One contextual banner at a time: an action waiting on the operator always outranks the paused notice, so the composer never has to compete with two. */}
      {pending ? (
        <div role="alert" className="mx-4 mb-2 flex shrink-0 items-center gap-3 rounded-lg border border-warning/40 bg-warning-solid/10 px-3 py-2 text-sm"><ShieldCheck className="size-4 shrink-0 text-warning" aria-hidden /><div className="min-w-0 flex-1"><p className="m-0 font-medium">{t("도구 실행 승인 대기")}</p><p className="m-0 truncate text-xs text-muted-foreground">{pending.action?.method || t("요청")} {pending.action?.path || ""}</p></div><button type="button" aria-label={t("실행 거부")} disabled={runControl.busy} onClick={() => void runControl.decide(pending.step, false)} className="inline-flex h-7 items-center gap-1 rounded-md border-0 bg-transparent px-2 text-sm font-medium shadow-none hover:bg-destructive/10 hover:text-destructive disabled:opacity-50">{runControl.deciding?.step === pending.step && !runControl.deciding.accept ? <LoaderCircle className="size-3.5 animate-spin" /> : <ShieldX className="size-3.5" />}{t("실행 거부")} <kbd className="rounded border border-border px-1 text-[10px] font-normal text-muted-foreground">D</kbd></button><button type="button" aria-label={t("실행 승인")} disabled={runControl.busy} onClick={() => void runControl.decide(pending.step, true)} className="inline-flex h-7 items-center gap-1 rounded-md bg-primary px-2 text-sm font-medium text-primary-foreground shadow-none hover:bg-primary/90 disabled:opacity-50">{runControl.deciding?.step === pending.step && runControl.deciding.accept ? <LoaderCircle className="size-3.5 animate-spin" /> : <ShieldCheck className="size-3.5" />}{t("실행 승인")} <kbd className="rounded border border-primary-foreground/30 px-1 text-[10px] font-normal text-primary-foreground/80">A</kbd></button></div>
      ) : (paused || pausing) && (
        <div role="status" className="mx-4 mb-2 flex shrink-0 items-center gap-2 rounded-lg border border-warning/40 bg-warning-solid/10 px-3 py-2 text-sm"><CirclePause className="size-4 shrink-0 text-warning" aria-hidden /><span className="min-w-0 flex-1">{runControl.control?.hold_reason ? `${t("Supervisor Hold")} — ${runControl.control.hold_reason}` : paused ? t("일시정지됨") : t("일시정지 중 — 지금 하던 단계를 마치고 멈춥니다")}{paused && pausedFor(runControl.control?.paused_at, now) && ` · ${pausedFor(runControl.control?.paused_at, now)}`}</span>{paused && <button type="button" disabled={runControl.busy} onClick={() => void runControl.resume()} className="inline-flex h-7 items-center gap-1.5 rounded-md border-0 bg-transparent px-2 text-sm font-medium shadow-none hover:bg-accent disabled:opacity-50 [&_svg]:size-3.5"><Play />{t("재개")}</button>}</div>
      )}
      <motion.div layout={calm ? false : "position"} transition={{ type: "spring", duration: 0.5, bounce: 0 }} className="w-full max-w-2xl shrink-0 self-center">
      <form className="shrink-0 px-4 pb-4" onSubmit={(event) => { event.preventDefault(); void send(); }}>
        <div className={cn("rounded-lg border border-input bg-background transition-colors focus-within:border-ring", active && !live && "opacity-60")}>
          <textarea
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); void send(); } }}
            rows={idle ? 3 : 1}
            maxLength={4000}
            disabled={!sendable || stopping}
            placeholder={placeholder}
            aria-label={t("에이전트에게 추가 지시")}
            className={cn("block max-h-32 w-full resize-none border-0 bg-transparent px-4 py-3 text-sm leading-5 text-foreground shadow-none outline-none ring-0 focus:border-0 focus:shadow-none focus:outline-none focus:ring-0 placeholder:text-muted-foreground", idle ? "min-h-24" : "min-h-11")}
          />
          {/* flex-wrap, not a single forced row: the approval menu, model name, step counter and the primary action all
              fighting one `ml-auto` row left nothing to give under a narrow pane — wrapping lets the step counter and
              buttons drop to a second line instead of compressing or clipping. */}
          <div className="flex flex-wrap items-center gap-2 px-3 pb-2.5">
            <ApprovalMenu runId={runId} />
            <DraftModelPicker runId={runId} onOpenRun={onOpenRun} fallback={run?.model ? <span className="inline-flex min-w-0 items-center gap-1.5 text-xs text-muted-foreground">{logoFor(run.model) ? <ModelLogo model={run.model} className="size-3.5" /> : <Sparkles className="size-3.5 shrink-0" aria-hidden />}<span className="truncate">{run.model}</span></span> : null} />
            <span className="ml-auto flex items-center gap-2 text-xs tabular-nums text-muted-foreground">{draft.length > 3600 && <span className={draft.length >= 4000 ? "font-medium text-destructive" : undefined}>{draft.length}/4000</span>}{!idle && <>{t("단계")} {step}{max ? ` / ${max}` : ""}</>}</span>
            {!stopping && button === "resume" && <button type="button" aria-label={t("재개")} title={t("재개")} disabled={runControl.busy} onClick={() => void runControl.resume()} className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-input bg-background px-2.5 text-xs font-medium text-foreground shadow-none transition-colors hover:bg-accent disabled:opacity-50"><Play className="size-3.5 fill-current" />{t("재개")}</button>}
            {stopping ? (
              <span role="status" className="inline-flex h-8 items-center gap-1.5 text-xs text-muted-foreground"><LoaderCircle className="size-3.5 animate-spin" aria-hidden />{t("중단하는 중")}</span>
            ) : live && !hasDraft ? (
              <button type="button" aria-label={t("중단")} onClick={() => void stop()} className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-border bg-background px-2.5 text-xs font-medium text-foreground shadow-none transition-colors hover:bg-accent"><Square className="size-3.5 fill-current" />{t("중단")}</button>
            ) : (
              <button type="submit" aria-label={t("지시 보내기")} disabled={!sendable || prompts.sending || !hasDraft} className="grid size-8 place-items-center rounded-lg border-0 bg-primary text-primary-foreground shadow-none transition-colors hover:bg-primary/90 disabled:pointer-events-none disabled:bg-muted disabled:text-muted-foreground"><ArrowUp className="size-4" /></button>
            )}
          </div>
        </div>
        {runControl.error && <p role="alert" className="m-0 px-1 pt-1.5 text-xs text-destructive">{t("일시정지·재개·승인 요청 실패")} — {runControl.error}</p>}
        {prompts.error && <p role="alert" className="m-0 px-1 pt-1.5 text-xs text-destructive">{t("지시 전송 실패")} — {prompts.error}</p>}
      </form>
      </motion.div>
      <AnimatePresence initial={false}>
      {idle && (
        <motion.div key="starters" exit={calm ? undefined : { opacity: 0, transition: { duration: 0.12 } }} className="grid w-full max-w-2xl grid-cols-2 gap-2 self-center px-4">
          {STARTERS.map((starter) => (
            <button key={starter} type="button" onClick={() => setDraft((current) => (current.trim() ? `${current.trim()} ${t(starter)}` : t(starter)))} className="h-9 truncate rounded-lg border border-border bg-background px-3 text-left text-xs text-muted-foreground shadow-none transition-colors hover:bg-accent hover:text-foreground">{t(starter)}</button>
          ))}
        </motion.div>
      )}
      </AnimatePresence>
    </section>
  );
  const side = <SidePanels runId={runId} live={live} idle={idle} log={log} shell={shell} trace={trace} />;

  return (
    <RunMonitorFrame feed={feed} side={side} summary={<LiveRunStatus runId={runId} live={live} idle={idle} status={status} usage={usage} />} header={<>
        <button type="button" aria-label={t("Run 목록")} onClick={onTogglePane} className="grid size-8 shrink-0 place-items-center rounded-md border-0 bg-transparent p-0 text-muted-foreground shadow-none hover:bg-accent hover:text-foreground max-lg:hidden"><PanelLeft className="size-4" /></button>
        <StatusMark live={live} ended={ended} paused={paused} idle={idle} />
        <h1 className="m-0 min-w-0 truncate text-sm font-medium" title={runId}>{named?.label || (idle ? t("새 Run") : title)}</h1>
        {/* The current step count lives in the composer footer, where it's visible while actually working the Run; this line
            only adds what that footer doesn't carry, so the two never show the same number in two places at once. */}
        <span className="min-w-0 flex-1 truncate text-xs tabular-nums text-muted-foreground">{[
          run?.goal_step != null ? t("{n}단계에서 목표 도달", { n: run.goal_step }) : "",
          ...(named?.tags ?? []).map((tag) => `#${tag}`),
          stopReason === "goal_reached" ? t("목표에 도달해 중단") : stopReason?.startsWith("violations:") ? t("RoE 위반 {n}회로 중단", { n: stopReason.split(":")[1] }) : "",
          run?.duration_sec ? (run.duration_sec < 60 ? t("{n}초", { n: Math.round(run.duration_sec) }) : t("{n}분", { n: Math.round(run.duration_sec / 60) })) : "",
          run?.model ?? "",
        ].filter(Boolean).join(" · ")}</span>
      </>} />
  );
}
