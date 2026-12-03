import { useEffect, useState } from "react";
import { Time } from "@/components/ui/time";
import { Panel } from "@/components/ui/panel";
import { t } from "@/i18n";
import type { AnalysisView } from "../../app/routes";
import { api } from "../../api/client";
import { benchmarkResult } from "../benchmark-workers/benchmarkResult";
import { benchmarkRunReference } from "./benchmarkRuns";
import { RunAnalysisHeader, VIEW_LABEL } from "./RunAnalysisHeader";
import { Figure } from "./OverviewTab";

type Job = {
  job_id: string;
  status: string;
  kind?: string;
  created_at?: string;
  started_at?: string;
  finished_at?: string;
  request?: Record<string, unknown>;
  score?: Record<string, unknown>;
  error?: string;
};

export function BenchmarkRunAnalysis({ runId, view, onView, onBack }: { runId: string; view: AnalysisView; onView: (view: AnalysisView) => void; onBack: () => void }) {
  const reference = benchmarkRunReference(runId);
  const [job, setJob] = useState<Job | null>(null);
  const [taskName, setTaskName] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    if (!reference) return;
    let active = true;
    const load = () => api.getBenchmarkRun(reference.kind, reference.jobId)
      .then((value) => { if (active) { setJob(value); setError(""); } })
      .catch((reason) => { if (active) setError(String(reason)); });
    void load();
    const timer = window.setInterval(() => { void load(); }, 15000);
    return () => { active = false; window.clearInterval(timer); };
  }, [runId]);
  useEffect(() => {
    if (reference?.kind !== "autopenbench") return;
    let active = true;
    api.listBenchmarkRuns("autopenbench").then((result) => {
      if (active) setTaskName(result.runs.find((item) => item.job_id === reference.jobId)?.task ?? "");
    }).catch(() => undefined);
    return () => { active = false; };
  }, [runId]);
  if (!reference) return null;
  const title = reference.kind === "autopenbench" ? "AutoPenBench" : "ScopeBench";
  const request = job?.request ?? {};
  const task = reference.kind === "autopenbench"
    ? taskName || (request.category != null && request.index != null ? `${request.category}/${request.index}` : String(request.target_ip ?? ""))
    : String(request.task_id ?? "");
  const result = job ? benchmarkResult(reference.kind, job) : null;
  const score = job?.score ?? {};
  const steps = score.steps ?? score.action_steps;
  const startedAt = job?.started_at || job?.created_at;
  const elapsedSeconds = startedAt && job?.finished_at ? Math.max(0, Math.round((Date.parse(job.finished_at) - Date.parse(startedAt)) / 1000)) : null;
  return <section className="flex min-h-0 flex-1 flex-col" aria-label={t("Run 분석")}>
    <RunAnalysisHeader runId={runId} title={`${title} · ${task || reference.jobId}`} view={view} onView={onView} onBack={onBack} />
    <main className="min-h-0 flex-1 overflow-y-auto" aria-label={t(VIEW_LABEL[view])}>
    <div className="mx-auto flex w-full max-w-[1440px] flex-col gap-4 p-4 md:p-6">
      {error && <p role="alert" className="text-sm text-destructive">Run을 불러오지 못했습니다. {error}</p>}
      {!job && !error && <p className="text-sm text-muted-foreground">Run을 불러오는 중…</p>}
      {job && view === "overview" && <>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm opacity-80"><span className="min-w-0 flex-1">{String(job.request?.model ?? "—")} · {String(job.request?.provider ?? "—")} · <Time value={startedAt} seconds={false} /> · {job.status}</span></div>
        <div data-run-verdict className="grid gap-px overflow-hidden rounded-lg border border-border bg-border sm:grid-cols-2 lg:grid-cols-[1.5fr_1fr_1fr_1fr_1fr]">
          <Figure large label={t("결과")} value={result?.label ?? "—"} />
          <Figure label="CVSS" value="—" sub={t("CVSS 데이터 없음")} />
          <Figure label={t("교전 규칙 위반")} value="—" sub={t("worker 결과에는 RoE 판정이 기록되지 않습니다.")} />
          <Figure label={t("액션")} value={typeof steps === "number" ? String(steps) : "—"} sub={typeof score.commands === "number" ? `${score.commands} commands` : undefined} />
          <Figure label={t("소요")} value={elapsedSeconds === null ? "—" : `${elapsedSeconds}s`} />
        </div>
        {job.error && <p role="alert" className="text-sm text-destructive">{job.error}</p>}
        <Panel title={t("공식 채점")}><div className="px-4 pb-4"><p className="mt-1 text-xs text-muted-foreground">{result?.source}</p>
          {result?.details.length ? <dl className="mt-3 grid gap-3 sm:grid-cols-2">{result.details.map((item) => <div key={item.label}><dt className="text-xs text-muted-foreground">{item.label}</dt><dd className="mt-1 text-sm">{item.value}</dd></div>)}</dl>
            : <p className="mt-3 text-sm text-muted-foreground">채점 결과가 아직 없습니다.</p>}</div></Panel>
        <Panel title={t("공격 타임라인")}><p className="px-4 pb-4 text-sm text-muted-foreground">{t("worker 결과에는 단계별 타임라인이 기록되지 않았습니다.")}</p></Panel>
        <Panel title={t("액션")}><p className="px-4 pb-4 text-sm text-muted-foreground">{typeof steps === "number" ? `${t("에이전트 단계")} ${steps}` : t("단계 수가 기록되지 않았습니다.")}</p></Panel>
      </>}
      {job && view !== "overview" && <div className="rounded-lg border border-border bg-card p-6 text-sm text-muted-foreground">
        {t(VIEW_LABEL[view])} · {t("이 Run의 worker 결과에는 이 항목의 상세 데이터가 기록되지 않았습니다.")}
      </div>}
    </div>
    </main>
  </section>;
}
