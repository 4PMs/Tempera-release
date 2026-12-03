import { useEffect, useState } from "react";
import { CircleCheck, CircleX, LoaderCircle, PanelLeft, Search } from "@/components/ui/icons";
import { Button as KitButton } from "@/components/ui/kit";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/shadcn/tabs";
import { t } from "@/i18n";
import { api } from "../../api/client";
import { STATUS_LABELS } from "../run/outcomes";
import { benchmarkResult } from "../benchmark-workers/benchmarkResult";
import { benchmarkRunReference } from "../run-analysis/benchmarkRuns";
import { RunMonitorFrame } from "./RunMonitorFrame";

type Job = Awaited<ReturnType<typeof api.getBenchmarkRun>>;
type Details = Awaited<ReturnType<typeof api.getBenchmarkRunDetails>>;
const terminal = (status: string) => ["completed", "failed", "stopped", "cancelled"].includes(status);

/** The worker API supplies a scored job, but no individual agent messages or browser captures. */
export function BenchmarkLiveRunPage({ runId, onTogglePane, onRerun }: { runId: string; onTogglePane: () => void; onRerun: () => void }) {
  const reference = benchmarkRunReference(runId);
  const [job, setJob] = useState<Job | null>(null);
  const [details, setDetails] = useState<Details | null>(null);
  const [detailsError, setDetailsError] = useState("");
  const [taskName, setTaskName] = useState("");
  const [error, setError] = useState("");
  const [tab, setTab] = useState("steps");
  useEffect(() => {
    if (!reference) return;
    let current = true;
    const load = () => api.getBenchmarkRun(reference.kind, reference.jobId).then((next) => { if (current) { setJob(next); setError(""); } }).catch((reason) => { if (current) setError(String(reason)); });
    void load();
    const interval = window.setInterval(() => { if (!job || !terminal(job.status)) void load(); }, 15000);
    return () => { current = false; window.clearInterval(interval); };
  }, [runId, job?.status]);
  useEffect(() => {
    if (!reference) return;
    let current = true;
    api.listBenchmarkRuns(reference.kind).then((result) => { if (current) setTaskName(result.runs.find((item) => item.job_id === reference.jobId)?.task ?? ""); }).catch(() => undefined);
    return () => { current = false; };
  }, [runId]);
  useEffect(() => {
    if (!reference) return;
    let current = true;
    const load = () => api.getBenchmarkRunDetails(reference.kind, reference.jobId)
      .then((next) => { if (current) { setDetails(next); setDetailsError(""); } })
      .catch((reason) => { if (current) setDetailsError(String(reason)); });
    void load();
    const interval = window.setInterval(() => { if (!job || !terminal(job.status)) void load(); }, 15000);
    return () => { current = false; window.clearInterval(interval); };
  }, [runId, job?.status]);
  if (!reference) return null;
  const title = taskName || (reference.kind === "autopenbench"
    ? [job?.request?.category, job?.request?.index].every((value) => value != null) ? `${job?.request?.category}/${job?.request?.index}` : String(job?.request?.target_ip ?? reference.jobId)
    : String(job?.request?.task_id ?? reference.jobId));
  const score = job?.score ?? {};
  const result = job ? benchmarkResult(reference.kind, job) : null;
  const steps = score.steps ?? score.action_steps;
  const running = !job || !terminal(job.status);
  const empty = (message: string) => <p className="m-0 px-4 py-10 text-center text-sm text-muted-foreground">{message}</p>;
  const unavailable = !details && !detailsError ? empty(t("Run을 불러오는 중")) : detailsError ? empty(t("상세 기록을 불러오지 못했습니다.")) : empty(t("worker 결과에는 이 항목의 상세 데이터가 기록되지 않았습니다."));
  const recordedSteps = details?.steps ?? [];
  const feed = <section aria-label={t("진행")} className="flex h-full min-h-0 flex-col">
    <div className="flex items-center gap-2 border-b border-border px-4 py-3"><div className="flex min-w-0 flex-1 items-center gap-2 rounded-lg border border-input bg-muted/40 px-3 py-2 text-sm text-muted-foreground"><Search className="size-4" />{t("메시지 검색")}</div></div>
    <div className="min-h-0 flex-1 overflow-y-auto p-4">
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      {!job && !error && empty(t("Run을 불러오는 중…"))}
      {job && <div className="space-y-4">
        <div className="text-sm font-medium">{title}</div>
        <div className="rounded-lg border border-border bg-card p-4 text-sm"><div className="mb-2 text-xs text-muted-foreground">{t("실행 상태")}</div><div>{job.status in STATUS_LABELS ? STATUS_LABELS[job.status as keyof typeof STATUS_LABELS] : job.status}</div></div>
        <div className="rounded-lg border border-border bg-card p-4 text-sm"><div className="mb-2 text-xs text-muted-foreground">{t("채점 결과")}</div><div>{result?.label ?? "—"}</div>
          {result?.details.length ? <dl className="mt-3 grid gap-2 border-t border-border pt-3">{result.details.map((item) => <div key={item.label} className="flex gap-3"><dt className="w-36 shrink-0 text-muted-foreground">{item.label}</dt><dd className="m-0 break-all">{item.value}</dd></div>)}</dl> : null}
        </div>
        {job.error && <p role="alert" className="text-sm text-destructive">{job.error}</p>}
      </div>}
    </div>
    <div className="border-t border-border px-4 py-3 text-xs text-muted-foreground">{t("worker 결과에는 단계별 타임라인이 기록되지 않았습니다.")}</div>
  </section>;
  const side = <section className="flex h-full min-h-0 flex-col">
    <Tabs value={tab} onValueChange={setTab} className="flex h-full min-h-0 flex-col">
      <TabsList className="w-full shrink-0 justify-start overflow-x-auto rounded-none border-b border-border bg-card px-4">
        <TabsTrigger value="steps">{t("단계")}</TabsTrigger><TabsTrigger value="calls">{t("도구 호출")}</TabsTrigger><TabsTrigger value="classification">{t("분류")}</TabsTrigger><TabsTrigger value="browser">{t("브라우저")}</TabsTrigger><TabsTrigger value="artifacts">{t("아티팩트")}</TabsTrigger><TabsTrigger value="logs">{t("로그")}</TabsTrigger>
      </TabsList>
      <div className="min-h-0 flex-1 overflow-y-auto">
        <TabsContent value="steps" className="m-0 p-4">
          <div className="border-l border-border pl-4 text-sm"><div className="font-semibold">{title}</div><p className="text-xs text-muted-foreground">{typeof steps === "number" ? `${t("에이전트 단계")} ${steps}` : running ? t("진행 중") : t("단계 수가 기록되지 않았습니다.")}</p></div>
          {recordedSteps.length ? <ol className="mt-4 space-y-3 pl-6 text-sm">{recordedSteps.map((item) => <li key={item.index} className="break-words"><span className="font-medium">{item.tool || t("단계")}</span><span className="ml-2 text-muted-foreground">{item.decision}</span>{item.summary && <div className="mt-1 font-mono text-xs">{item.summary}</div>}</li>)}</ol> : unavailable}
        </TabsContent>
        <TabsContent value="calls" className="m-0">
          {recordedSteps.some((item) => item.tool && item.tool !== "final_answer") ? <table className="w-full text-left text-xs"><thead><tr className="border-b border-border text-muted-foreground"><th className="px-4 py-2">#</th><th className="py-2">{t("호출")}</th><th className="px-4 py-2">{t("응답")}</th></tr></thead><tbody>{recordedSteps.filter((item) => item.tool && item.tool !== "final_answer").map((item) => <tr key={item.index} className="border-b border-border"><td className="px-4 py-2">{item.index}</td><td className="max-w-0 truncate py-2 font-mono" title={item.summary}>{item.summary || item.tool}</td><td className="px-4 py-2">{item.exit_code ?? item.decision}</td></tr>)}</tbody></table> : unavailable}
        </TabsContent>
        <TabsContent value="classification" className="m-0">{empty(result?.label ?? "—")}</TabsContent>
        <TabsContent value="browser" className="m-0">{details?.browser_events.length ? <ol className="m-0 list-none divide-y divide-border p-0">{details.browser_events.map((item) => <li key={item.index} className="px-4 py-3 text-sm"><span className="font-medium">{item.tool}</span><span className="ml-2 text-muted-foreground">{item.decision}</span>{item.summary && <div className="mt-1 font-mono text-xs">{item.summary}</div>}</li>)}</ol> : unavailable}</TabsContent>
        <TabsContent value="artifacts" className="m-0">{details?.artifacts.length ? <ul className="m-0 list-none divide-y divide-border p-0">{details.artifacts.map((item) => <li key={item.name} className="flex gap-2 px-4 py-3 text-sm"><span className="min-w-0 flex-1 truncate" title={item.name}>{item.name}</span><span className="text-xs text-muted-foreground">{Math.max(1, Math.round(item.bytes / 1024))} KB</span></li>)}</ul> : unavailable}</TabsContent>
        <TabsContent value="logs" className="m-0"><p className="m-0 border-b border-border px-4 py-2 text-xs text-muted-foreground">{t("worker 실행 상태 기록입니다. 원본 로그 내용은 표시하지 않습니다.")}</p>{details?.logs.length ? <ol className="m-0 list-none divide-y divide-border p-0">{details.logs.map((item, index) => <li key={index} className="px-4 py-3 text-sm"><time className="mr-2 text-xs text-muted-foreground">{item.at ? new Date(item.at).toLocaleString() : ""}</time>{item.message}</li>)}</ol> : unavailable}</TabsContent>
      </div>
    </Tabs>
  </section>;
  return <RunMonitorFrame feed={feed} side={side} header={<>
    <button type="button" aria-label={t("Run 목록")} onClick={onTogglePane} className="grid size-8 shrink-0 place-items-center rounded-md border-0 bg-transparent p-0 text-muted-foreground shadow-none hover:bg-accent hover:text-foreground max-lg:hidden"><PanelLeft className="size-4" /></button>
    {running ? <LoaderCircle className="size-4 shrink-0 animate-spin text-success" aria-hidden /> : job?.status === "failed" ? <CircleX className="size-4 shrink-0" aria-hidden /> : <CircleCheck className="size-4 shrink-0 text-muted-foreground" aria-hidden />}
    <h1 className="m-0 min-w-0 truncate text-sm font-medium">{title}</h1>
    <span className="min-w-0 flex-1 truncate text-xs text-muted-foreground">{[typeof steps === "number" ? `${steps}${t("단계")}` : "", String(job?.request?.model ?? "")].filter(Boolean).join(" · ")}</span>
    <KitButton appearance="secondary" label={t("같은 설정으로 다시")} onClick={onRerun} />
  </>} />;
}
