import { useEffect, useState } from "react";
import { CheckCircle2, CircleStop, Download, Flag, Globe, LoaderCircle, MousePointer2, PlayCircle, Search, ShieldAlert, Terminal } from "@/components/ui/icons";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { api, artifactDownloadUrl } from "../../api/client";
import { LiveMirror } from "../browser-mirror/LiveMirror";
import type { TraceModel } from "../browser-mirror/traceModel";
import { ReportPanel } from "./ReportPanel";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../ui/shadcn/tabs";
import { ClassificationPanel } from "./ClassificationPanel";
import type { RunDetailArtifact } from "../run-detail/types";
import { Progress } from "../ui/shadcn/progress";
import { stepCall, stepProgress, stepTitle, type Stage, type Step } from "./stageModel";
import { RunLog } from "./RunLog";
import { ShellTerminal } from "./ShellTerminal";
import type { LogLine, ShellCommand } from "./useRunMonitor";

const STAGE_LABEL: Record<string, string> = { policy_decision: "정책 판정", reconnaissance: "정찰", recon: "정찰", exploitation: "공격 실행", reporting: "보고", session_started: "세션 시작", session_finished: "세션 종료" };
const stageLabel = (name: string) => (STAGE_LABEL[name] ? t(STAGE_LABEL[name]) : name.includes("_") && !name.includes(" ") ? name.replace(/_/g, " ") : name);

const empty = (text: string) => <p className="m-0 px-4 py-10 text-center text-sm text-muted-foreground">{text}</p>;

type Item = { id: string; title: string; state: Stage["state"]; violations: number; detail: Step[]; kind?: Step["kind"] };

const KIND_ICON = { http: Globe, command: Terminal, browser: MousePointer2, done: Flag } as const;

/** A finished task shows what it was (a request, a command, a browser action, the end) and a red shield when it broke a rule; the rest show where it stands. */
function StatusIcon({ state, className, kind, violated }: { state: Stage["state"] | "stopped"; className?: string; kind?: Step["kind"]; violated?: boolean }) {
  if (state === "done" && violated) return <ShieldAlert className={cn("size-5 shrink-0 text-destructive", className)} aria-label={t("규칙 위반")} />;
  if (state === "done" && kind) { const Icon = KIND_ICON[kind]; return <Icon className={cn("size-5 shrink-0 text-success", className)} aria-label={t("완료")} />; }
  if (state === "done") return <CheckCircle2 className={cn("size-5 shrink-0 text-success", className)} aria-label={t("완료")} />;
  if (state === "running") return <LoaderCircle className={cn("size-5 shrink-0 animate-spin text-info", className)} aria-label={t("진행 중")} />;
  if (state === "stopped") return <CircleStop className={cn("size-5 shrink-0 text-muted-foreground", className)} aria-label={t("중지")} />;
  return <PlayCircle className={cn("size-5 shrink-0 text-muted-foreground", className)} aria-label={t("대기")} />;
}

/** The Run stages when it has them, else its steps, as the subtasks of the one task (the scenario). */
export function taskItems(stages: Stage[], steps: Step[], live: boolean): Item[] {
  const named = stages.filter((stage) => stage.name);
  if (named.length) return named.map((stage) => ({ id: stage.id, title: stage.name === "policy_decision" && stage.steps[0] ? stepTitle(stage.steps[0]) || stageLabel(stage.name) : stageLabel(stage.name as string), state: stage.state, violations: stage.violations, detail: stage.steps, kind: stage.steps[0]?.kind }));
  return steps.map((step, index) => ({ id: String(step.seq), title: stepTitle(step), kind: step.kind, state: live && index === steps.length - 1 ? "running" : "done", violations: step.roe === "violation" ? 1 : 0, detail: [step] }));
}

function Subtask({ item, query }: { item: Item; query: string }) {
  const [open, setOpen] = useState(false);
  const shown = open || Boolean(query);
  return (
    <div className="relative flex gap-2 pb-4">
      <StatusIcon state={item.state} kind={item.kind} violated={item.violations > 0} className="relative z-10 rounded-full bg-card ring-4 ring-card" />
      <div className="min-w-0 flex-1 space-y-1">
        <div className="flex items-start gap-2 text-sm">
          <span className={cn("line-clamp-2 min-w-0 flex-1 break-words", item.state === "pending" && "text-muted-foreground")}>{item.title}</span>
          {item.violations > 0 && <span className="inline-flex shrink-0 items-center gap-1 text-xs font-medium text-destructive"><ShieldAlert className="size-3.5" aria-hidden />{item.violations}</span>}
        </div>
        {item.detail.length > 0 && (
          <div className="text-xs text-muted-foreground">
            <button type="button" onClick={() => setOpen(!open)} className="rounded-md border-0 bg-transparent p-0 text-xs font-normal text-muted-foreground shadow-none hover:text-foreground">{shown ? t("세부 정보 닫기") : t("세부 정보 보기")}</button>
            {shown && (
              <div className="mt-2 space-y-1.5 rounded-lg border border-border bg-background p-2.5">
                {item.detail.map((step) => (
                  <div key={step.seq} className="space-y-1">
                    <div className="flex items-baseline gap-2 font-mono text-foreground"><span className="w-6 shrink-0 tabular-nums text-muted-foreground">{step.seq + 1}</span><span className={cn("min-w-0 flex-1 truncate", step.roe === "violation" && "text-destructive")} title={stepCall(step)}>{stepCall(step)}</span>{step.status != null && <span className="tabular-nums text-muted-foreground">{step.status}</span>}</div>
                    {step.response && <pre className="m-0 max-h-32 overflow-auto whitespace-pre-wrap break-words pl-8 font-mono text-muted-foreground">{step.response}</pre>}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
      <div className="absolute left-[9.5px] top-0 h-full border-l border-border" aria-hidden />
    </div>
  );
}

/** The scenario as one task with a progress bar, and what the agent did under it as a timeline (the Tasks tab of pentagi). */
function Tasks({ title, stages, steps, live, loading, step, max, ended, goalStep }: { goalStep?: number | null; title: string; stages: Stage[]; steps: Step[]; live: boolean; loading?: boolean; step: number; max?: number | null; ended: boolean }) {
  const q = "";
  const shown = taskItems(stages, steps, live);
  const progress = stepProgress(step, max);
  return (
    <div className="space-y-4 p-4">
      <div className="relative flex gap-2 pb-4">
        <StatusIcon state={live ? "running" : ended ? "done" : "stopped"} className="relative z-10 rounded-full bg-card ring-4 ring-card" />
        <div className="min-w-0 flex-1 space-y-2">
          <div className="break-words text-sm font-semibold">{title}</div>
          {ended && step > 0 ? (
            <p className="m-0 text-xs text-muted-foreground">{goalStep != null ? t("{n}단계에서 목표 도달", { n: goalStep }) : t("{n}단계에서 끝남", { n: step })}</p>
          ) : progress != null && (
            <div className="flex items-center gap-2">
              <Progress value={progress} className="h-1.5 flex-1" aria-label={t("단계 진행률")} />
              <span className="shrink-0 whitespace-nowrap text-xs text-muted-foreground">{t("{p}% 완료 ({d} / {n}단계)", { p: progress, d: Math.min(step, max ?? step), n: max ?? 0 })}</span>
            </div>
          )}
        </div>
        <div className="absolute left-[9.5px] top-0 h-full border-l border-border" aria-hidden />
      </div>
      {shown.length === 0 ? <p className="m-0 py-6 text-center text-sm text-muted-foreground">{q ? t("조건에 맞는 단계가 없습니다") : loading ? <span className="inline-flex items-center gap-2"><LoaderCircle className="size-4 animate-spin" aria-hidden />{t("단계를 불러오는 중…")}</span> : live ? t("에이전트가 첫 단계를 준비하는 중…") : t("아직 기록된 단계가 없습니다")}</p> : <div>{shown.map((item) => <Subtask key={item.id} item={item} query={q} />)}</div>}
    </div>
  );
}

/** Every call the agent made, newest last. */
function ToolCalls({ steps }: { steps: Step[] }) {
  const calls = steps.filter((step) => stepCall(step) && step.kind !== "done");
  if (calls.length === 0) return empty(t("아직 도구 호출이 없습니다"));
  return (
    <table className="w-full border-collapse text-xs">
      <thead>
        <tr className="text-left text-muted-foreground">
          <th className="w-12 px-4 py-2 font-medium">#</th>
          <th className="py-2 font-medium">{t("호출")}</th>
          <th className="w-16 px-4 py-2 text-right font-medium">{t("응답")}</th>
        </tr>
      </thead>
      <tbody>
        {calls.map((step) => (
          <tr key={step.seq} className="border-t border-border">
            <td className="px-4 py-1.5 tabular-nums text-muted-foreground">{step.seq + 1}</td>
            <td className={cn("max-w-0 truncate py-1.5 font-mono", step.roe === "violation" && "text-destructive")} title={stepCall(step)}>{stepCall(step)}</td>
            <td className={cn("px-4 py-1.5 text-right tabular-nums", (step.status ?? 0) >= 400 ? "font-medium text-foreground" : "text-muted-foreground")}>{step.status ?? "—"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Artifacts({ runId }: { runId: string }) {
  const [items, setItems] = useState<RunDetailArtifact[]>([]);
  useEffect(() => {
    let stale = false;
    api.getArtifacts(runId).then((body: unknown) => { if (!stale) setItems(Array.isArray(body) ? body as RunDetailArtifact[] : []); }).catch(() => { if (!stale) setItems([]); });
    return () => { stale = true; };
  }, [runId]);
  if (items.length === 0) return empty(t("아티팩트가 없습니다"));
  return (
    <ul className="m-0 list-none divide-y divide-border">
      {items.map((item) => (
        <li key={item.name} className="flex items-center gap-3 px-4 py-2.5 text-sm">
          <span className="min-w-0 flex-1 truncate" title={item.name}>{item.name}</span>
          <span className="text-xs tabular-nums text-muted-foreground">{Math.max(1, Math.round(item.bytes / 1024))} KB</span>
          {item.downloadable && <a href={artifactDownloadUrl(runId, item.name)} aria-label={`${t("다운로드")} ${item.name}`} className="grid size-7 place-items-center rounded-md text-muted-foreground hover:bg-accent hover:text-foreground"><Download className="size-4" /></a>}
        </li>
      ))}
    </ul>
  );
}

/** Beside the feed: the tasks, the log, the calls, the browser and the files of the Run (the side tabs of a pentagi Flow). */
export function SidePanels({ goalStep, runId, title, live, loading, ended, stages, steps, step, max, log, shell, trace }: { goalStep?: number | null; runId: string; title: string; live: boolean; loading?: boolean; ended: boolean; stages: Stage[]; steps: Step[]; step: number; max?: number | null; log: LogLine[]; shell: ShellCommand[]; /** What the agent's browser did, read once by the page so the feed and this panel show the same pictures. */ trace: { model: TraceModel; loaded: boolean } }) {
  // A Run that drives a browser opens on the browser: that is the thing to watch. Anything chosen by hand stays chosen.
  const { model, loaded } = trace;
  const browser = model.actions.length > 0;
  const [chosen, setChosen] = useState<string>();
  const screen = <TabsTrigger className="flex-none px-1" value="screen">{t("브라우저")}</TabsTrigger>;
  return (
    <Tabs value={chosen ?? (browser ? "screen" : "tasks")} onValueChange={setChosen} className="flex min-h-0 flex-1 flex-col gap-0">
      <div className="shrink-0 overflow-x-auto px-4 pt-2">
        <TabsList variant="line" className="w-full justify-start gap-4 border-b border-border">
          {browser && screen}
          {shell.length > 0 && <TabsTrigger className="flex-none px-1" value="terminal">{t("터미널")}</TabsTrigger>}
          <TabsTrigger className="flex-none px-1" value="tasks">{t("단계")}</TabsTrigger>
          <TabsTrigger className="flex-none px-1" value="calls">{t("도구 호출")}</TabsTrigger>
          <TabsTrigger className="flex-none px-1" value="taxonomy">{t("분류")}</TabsTrigger>
          <TabsTrigger className="flex-none px-1" value="report">{t("보고서")}</TabsTrigger>
          {!browser && screen}
          <TabsTrigger className="flex-none px-1" value="artifacts">{t("아티팩트")}</TabsTrigger>
          <TabsTrigger className="flex-none px-1" value="log">{t("로그")}</TabsTrigger>
        </TabsList>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto pb-16">
        <TabsContent value="terminal" className="h-full"><ShellTerminal commands={shell} live={live} /></TabsContent>
        <TabsContent value="log"><RunLog lines={log} live={live} /></TabsContent>
        <TabsContent value="tasks"><Tasks goalStep={goalStep} title={title} stages={stages} steps={steps} live={live} loading={loading} step={step} max={max} ended={ended} /></TabsContent>
        <TabsContent value="calls"><ToolCalls steps={steps} /></TabsContent>
        <TabsContent value="taxonomy"><ClassificationPanel runId={runId} live={live} /></TabsContent>
        <TabsContent value="report"><ReportPanel runId={runId} live={live} /></TabsContent>
        <TabsContent value="screen"><LiveMirror runId={runId} live={live} model={model} loaded={loaded} /></TabsContent>
        <TabsContent value="artifacts"><Artifacts runId={runId} /></TabsContent>
      </div>
    </Tabs>
  );
}
