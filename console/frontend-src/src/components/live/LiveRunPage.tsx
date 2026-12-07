import { DraftModelPicker } from "./DraftModelPicker";
import { AitlSwitch } from "./AitlSwitch";
import { SessionSwitcher } from "./SessionSwitcher";
import { LiveSummaryLine } from "./LiveSummaryLine";
import { useEffect, useMemo, useState } from "react";
import { ArrowUp, CircleCheck, CirclePause, CircleStop, LoaderCircle, PanelLeft, Pause, Play, ShieldCheck, ShieldX, Sparkles, Square } from "@/components/ui/icons";
import { Button as KitButton } from "@/components/ui/kit";
import { confirm } from "@/components/ui/confirm";
import { t } from "@/i18n";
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
import { groupStages, toAgentSteps, type Step } from "./stageModel";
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
  onRerun: () => void;
  /** Shows or hides the list of Runs beside the page. */
  onTogglePane: () => void;
  /** Opens another Run: the draft that replaces this one when its model is changed. */
  onOpenRun?: (runId: string) => void;
};

function StatusMark({ live, ended, paused }: { live: boolean; ended: boolean; paused: boolean }) {
  if (paused) return <CirclePause className="size-4 shrink-0 text-warning" aria-hidden />;
  if (live) return <LoaderCircle className="size-4 shrink-0 animate-spin text-success" aria-hidden />;
  if (ended) return <CircleCheck className="size-4 shrink-0 text-muted-foreground" aria-hidden />;
  return <CircleStop className="size-4 shrink-0 text-muted-foreground" aria-hidden />;
}

function seconds(value: number | null | undefined) {
  if (value == null || !Number.isFinite(Number(value))) return "—";
  const total = Math.max(0, Math.round(Number(value)));
  const minutes = Math.floor(total / 60);
  return minutes ? `${minutes}m ${total % 60}s` : `${total}s`;
}

function ExecutionContract({ status, contract, usage }: { status?: import("../../types/live").LiveStatus; contract?: Record<string, any>; usage?: Record<string, any> }) {
  const runtime = contract?.effective_configuration?.runtime ?? contract?.runtime ?? {};
  const budgets = contract?.budgets ?? {};
  const maxSeconds = status?.max_run_seconds ?? runtime.max_run_seconds;
  const tokenBudget = status?.token_budget ?? usage?.budget ?? budgets.run_token_budget;
  const tokens = status?.tokens_used ?? usage?.total_tokens;
  const step = status?.step;
  const maxSteps = status?.max_steps ?? runtime.max_steps;
  const goal = status?.goal_status ?? (status?.goal_success === true ? "met" : status?.goal_success === false ? "unmet" : "in_progress");
  const reason = status?.termination_reason ?? (status?.state === "paused" ? "operator_paused" : status?.state && !["running", "queued"].includes(status.state) ? status.state : "—");
  return <section aria-label={t("Run execution contract")} className="mx-4 mb-3 rounded-lg border border-border bg-background px-3 py-2.5 text-xs">
    <div className="mb-2 flex items-center justify-between gap-2 font-medium"><span>{t("Run execution contract")}</span><span className="text-muted-foreground">{t("Effective values")}</span></div>
    <div className="grid grid-cols-2 gap-x-4 gap-y-2 md:grid-cols-4">
      <div><div className="text-muted-foreground">{t("Deadline")}</div><div>{seconds(maxSeconds)}</div></div>
      <div><div className="text-muted-foreground">{t("Elapsed / remaining")}</div><div>{seconds(status?.elapsed_sec)} / {seconds(status?.remaining_sec)}</div></div>
      <div><div className="text-muted-foreground">{t("Token budget / used")}</div><div>{tokenBudget == null ? "—" : Number(tokenBudget).toLocaleString()} / {tokens == null ? "—" : Number(tokens).toLocaleString()}</div></div>
      <div><div className="text-muted-foreground">{t("Steps")}</div><div>{step == null ? "—" : step} / {maxSteps == null ? t("unbounded") : maxSteps}</div></div>
      <div><div className="text-muted-foreground">{t("Goal")}</div><div>{goal}{status?.open_goals != null ? ` · ${status.open_goals} ${t("open")}` : ""}</div></div>
      <div><div className="text-muted-foreground">{t("Stop reason")}</div><div>{reason}</div></div>
    </div>
  </section>;
}

/**
 * A Run as a pentagi Flow page: the title with its state and a Report menu on top; on the left what the agent is doing as messages
 * (search, filter, a card per step) with the box under them to give it more instructions or stop it; on the right the tabs (tasks,
 * terminal, calls, browser, files). The divider between the two moves. Opens on a finished Run too, as its record.
 */
export function LiveRunPage({ runId, run, title, onStop, onRerun, onTogglePane, onOpenRun }: Props) {
  const token = getRunStatusToken(run?.status);
  const active = run ? isActiveRunStatus(run.status) : true;
  const live = active && token !== "stopping" && token !== "finalizing";
  // A Run that has ended takes a follow-up instruction too: the server continues it from where it stopped.
  const sendable = live || !active;
  const ended = token === "completed" || token === "partial" || token === "failed";
  const { status, contract, usage, actions, overlay, log, shell, loaded } = useRunMonitor(runId, active);
  const trace = useBrowserTrace(runId, live);
  const prompts = useLiveRun(runId, run?.status ?? "running");
  const runControl = useRunControl(runId, active);
  const paused = runControl.control?.paused === true;
  const pending = runControl.control?.pending;
  const button = pauseButton(runControl.control, live);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => { if (!paused) return undefined; const timer = window.setInterval(() => setNow(Date.now()), 30000); return () => window.clearInterval(timer); }, [paused]);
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
  const stages = useMemo(() => groupStages(steps, overlay?.capability_stages ?? [], live), [steps, overlay, live]);
  // The step the Run is on is what the feed shows. The count the server reports is refreshed every few seconds and trails the steps already on screen, so the
  // two would disagree ("step 8" in the feed, "5 / 8" below it); it is read as a floor only.
  const step = Math.max(status?.step ?? run?.step ?? run?.steps ?? 0, steps.length);
  const max = status?.max_steps ?? run?.max_steps;
  const operator = useMemo(() => prompts.conversation.filter((message) => message.source === "console"), [prompts.conversation]);

  // A browser step shows the picture taken after it (the album keeps one per browser action, by the action's number).
  const pictureOf = (item: Step) => {
    const capture = item.kind === "browser" ? trace.model.actions.find((action) => action.seq === item.seq)?.capture : undefined;
    return capture ? albumMediaUrl(runId, capture) : undefined;
  };
  const send = async () => {
    const content = draft.trim();
    if (!content || prompts.sending || !sendable) return;
    if (await prompts.send(content)) setDraft("");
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
  const stop = async () => {
    if (stopping) return;
    if (!(await confirm({ title: t("이 Run을 중단할까요?"), description: t("에이전트가 지금 하던 호출까지만 마치고 멈춥니다. 다시 실행하려면 새 Run으로 시작해야 합니다."), confirmLabel: t("중단"), destructive: true }))) return;
    setStopping(true);
    try { await onStop(); } catch { setStopping(false); }
  };
  const placeholder = stopping ? t("중단하는 중입니다…") : live ? t("에이전트에게 지시") : !active ? t("종료된 Run에 후속 지시를 보내면 이어서 실행합니다") : t("마무리하는 중입니다");
  const hasDraft = draft.trim().length > 0;

  const feed = (
    <section aria-label={t("진행")} className="flex h-full min-h-0 flex-col">
      <SessionSwitcher runId={runId} live={live} />
      <StepFeed steps={steps} operator={operator} live={live} loading={!loaded} pictureOf={pictureOf} waiting={{ latest: log.at(-1)?.text, latestAt: log.at(-1)?.timestamp, startedAt: run?.started_at }} />
      <ExecutionContract status={status} contract={contract} usage={usage} />
      {pending && <div role="alert" className="mx-4 mb-2 flex shrink-0 items-center gap-3 rounded-lg border border-warning/40 bg-warning-solid/10 px-3 py-2 text-sm"><ShieldCheck className="size-4 shrink-0 text-warning" aria-hidden /><div className="min-w-0 flex-1"><p className="m-0 font-medium">{t("도구 실행 승인 대기")}</p><p className="m-0 truncate text-xs text-muted-foreground">{pending.action?.method || t("요청")} {pending.action?.path || ""}</p></div><button type="button" disabled={runControl.busy} onClick={() => void runControl.decide(pending.step, false)} className="inline-flex h-7 items-center gap-1 rounded-md border-0 bg-transparent px-2 text-sm font-medium shadow-none hover:bg-destructive/10 hover:text-destructive disabled:opacity-50"><ShieldX className="size-3.5" />{t("실행 거부")}</button><button type="button" disabled={runControl.busy} onClick={() => void runControl.decide(pending.step, true)} className="inline-flex h-7 items-center gap-1 rounded-md bg-primary px-2 text-sm font-medium text-primary-foreground shadow-none hover:bg-primary/90 disabled:opacity-50"><ShieldCheck className="size-3.5" />{t("실행 승인")}</button></div>}
      {paused && <div role="status" className="mx-4 mb-2 flex shrink-0 items-center gap-2 rounded-lg border border-warning/40 bg-warning-solid/10 px-3 py-2 text-sm"><CirclePause className="size-4 shrink-0 text-warning" aria-hidden /><span className="min-w-0 flex-1">{runControl.control?.hold_reason ? `${t("Supervisor Hold")} — ${runControl.control.hold_reason}` : t("일시정지됨 — 지금 하던 단계를 마치고 멈춥니다")}{pausedFor(runControl.control?.paused_at, now) && ` · ${pausedFor(runControl.control?.paused_at, now)}`}</span><button type="button" disabled={runControl.busy} onClick={() => void runControl.resume()} className="inline-flex h-7 items-center gap-1.5 rounded-md border-0 bg-transparent px-2 text-sm font-medium shadow-none hover:bg-accent disabled:opacity-50 [&_svg]:size-3.5"><Play />{t("재개")}</button></div>}
      {onOpenRun && <DraftModelPicker runId={runId} onOpenRun={onOpenRun} />}
      <form className="shrink-0 px-4 pb-4" onSubmit={(event) => { event.preventDefault(); void send(); }}>
        <div className={cn("rounded-lg border border-input bg-background transition-colors focus-within:border-ring", active && !live && "opacity-60")}>
          <textarea
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); void send(); } }}
            rows={1}
            maxLength={4000}
            disabled={!sendable || paused || stopping}
            placeholder={placeholder}
            aria-label={t("에이전트에게 추가 지시")}
            className="block max-h-32 min-h-11 w-full resize-none border-0 bg-transparent px-4 py-3 text-sm leading-5 text-foreground shadow-none outline-none ring-0 focus:border-0 focus:shadow-none focus:outline-none focus:ring-0 placeholder:text-muted-foreground"
          />
          <div className="flex items-center gap-2 px-3 pb-2.5">
            {run?.model && <span className="inline-flex min-w-0 items-center gap-1.5 text-xs text-muted-foreground">{logoFor(run.model) ? <ModelLogo model={run.model} className="size-3.5" /> : <Sparkles className="size-3.5 shrink-0" aria-hidden />}<span className="truncate">{run.model}</span></span>}
            <span className="ml-auto text-xs tabular-nums text-muted-foreground">{t("단계")} {step}{max ? ` / ${max}` : ""}</span>
            {!stopping && button !== "none" && <button type="button" aria-label={button === "pause" ? t("일시정지") : t("재개")} title={button === "pause" ? t("일시정지") : t("재개")} disabled={runControl.busy} onClick={() => void (button === "pause" ? runControl.pause() : runControl.resume())} className="grid size-8 place-items-center rounded-lg border border-input bg-background text-foreground shadow-none transition-colors hover:bg-accent disabled:opacity-50">{button === "pause" ? <Pause className="size-3.5 fill-current" /> : <Play className="size-3.5 fill-current" />}</button>}
            {stopping ? (
              <span role="status" className="inline-flex h-8 items-center gap-1.5 text-xs text-muted-foreground"><LoaderCircle className="size-3.5 animate-spin" aria-hidden />{t("중단하는 중")}</span>
            ) : live && !hasDraft ? (
              <button type="button" aria-label={t("중단")} onClick={() => void stop()} className="grid size-8 place-items-center rounded-lg border-0 border border-border bg-background text-foreground shadow-none transition-colors hover:bg-accent"><Square className="size-3.5 fill-current" /></button>
            ) : (
              <button type="submit" aria-label={t("지시 보내기")} disabled={!sendable || prompts.sending || !hasDraft} className="grid size-8 place-items-center rounded-lg border-0 bg-primary text-primary-foreground shadow-none transition-colors hover:bg-primary/90 disabled:pointer-events-none disabled:bg-muted disabled:text-muted-foreground"><ArrowUp className="size-4" /></button>
            )}
          </div>
        </div>
        {runControl.error && <p role="alert" className="m-0 px-1 pt-1.5 text-xs text-destructive">{runControl.error}</p>}
        {prompts.error && <p role="alert" className="m-0 px-1 pt-1.5 text-xs text-destructive">{prompts.error}</p>}
      </form>
    </section>
  );
  const side = <SidePanels goalStep={run?.goal_step} runId={runId} title={title} live={live} loading={!loaded} ended={ended} stages={stages} steps={steps} step={step} max={max} log={log} shell={shell} trace={trace} />;

  return (
    <RunMonitorFrame feed={feed} side={side} summary={<LiveSummaryLine runId={runId} live={live} />} header={<>
        <button type="button" aria-label={t("Run 목록")} onClick={onTogglePane} className="grid size-8 shrink-0 place-items-center rounded-md border-0 bg-transparent p-0 text-muted-foreground shadow-none hover:bg-accent hover:text-foreground max-lg:hidden"><PanelLeft className="size-4" /></button>
        <StatusMark live={live} ended={ended} paused={paused} />
        <h1 className="m-0 min-w-0 truncate text-sm font-medium" title={runId}>{named?.label || title}</h1>
        <span className="min-w-0 flex-1 truncate text-xs tabular-nums text-muted-foreground">{[
          run?.goal_step != null ? t("{n}단계에서 목표 도달", { n: run.goal_step }) : step > 0 ? t("{n}단계", { n: step }) : "",
          ...(named?.tags ?? []).map((tag) => `#${tag}`),
          stopReason === "goal_reached" ? t("목표에 도달해 중단") : stopReason?.startsWith("violations:") ? t("RoE 위반 {n}회로 중단", { n: stopReason.split(":")[1] }) : "",
          run?.duration_sec ? (run.duration_sec < 60 ? t("{n}초", { n: Math.round(run.duration_sec) }) : t("{n}분", { n: Math.round(run.duration_sec / 60) })) : "",
          run?.model ?? "",
        ].filter(Boolean).join(" · ")}</span>
        <AitlSwitch runId={runId} />
        <KitButton appearance="secondary" label={t("같은 설정으로 다시")} onClick={onRerun} />
      </>} />
  );
}
