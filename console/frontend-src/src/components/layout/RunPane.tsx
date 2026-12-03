import { useEffect, useMemo, useState } from "react";
import { api } from "../../api/client";
import { benchmarkPageRun } from "../run-analysis/benchmarkRuns";
import type { BenchmarkKind } from "../benchmark-workers/benchmarkResult";
import { useEnvironment } from "../../app/environment";
import { useRunLabels } from "../live/useRunLabels";
import { CircleCheck, CircleStop, CircleX, LoaderCircle, Square } from "@/components/ui/icons";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Button as KitButton, Progress, Search as KitSearch } from "@/components/ui/kit";
import { confirm } from "@/components/ui/confirm";
import { isActiveRunStatus } from "../../constants/status";
import { formatRelativeTime } from "../../utils/format";
import type { PageRun } from "../run-history/types";
import { stepProgress } from "../live/stageModel";

const RECENT_SHOWN = 12;

function Mark({ run }: { run: PageRun }) {
  if (isActiveRunStatus(run.status)) return <LoaderCircle className="size-4 shrink-0 animate-spin text-success" aria-hidden />;
  if (run.status === "stopped" || run.status === "interrupted") return <CircleStop className="size-4 shrink-0 text-muted-foreground" aria-hidden />;
  if (run.status === "failed" || run.status === "invalid") return <CircleX className="size-4 shrink-0 text-foreground" aria-hidden />;
  return <CircleCheck className="size-4 shrink-0 text-muted-foreground" aria-hidden />;
}

/**
 * The second pane of the Run page, in the manner of a chat app's conversation list (Open WebUI, chatbot-ui): a new-Run button and a search
 * on top, then the Runs going now and the ones that ended lately. Pressing one opens it beside the list; the stop button shows on hover.
 */
export function RunPane({ runs, kind = "js", openRunId, titleOf, onNew, onOpen, onStop }: { runs: PageRun[]; kind?: "js" | BenchmarkKind; openRunId?: string; titleOf: (run: PageRun) => string; onNew: () => void; onOpen: (runId: string) => void; onStop: (run: PageRun) => void }) {
  const [query, setQuery] = useState("");
  const [benchmarkRuns, setBenchmarkRuns] = useState<PageRun[]>([]);
  const [benchmarkError, setBenchmarkError] = useState(false);
  const { environment } = useEnvironment();
  useEffect(() => {
    if (kind === "js") { setBenchmarkRuns([]); setBenchmarkError(false); return; }
    let active = true;
    const refresh = () => api.listBenchmarkRuns(kind)
      .then((result) => { if (active) { setBenchmarkRuns(result.runs.map((job) => benchmarkPageRun(kind, job, environment ?? kind))); setBenchmarkError(false); } })
      .catch(() => { if (active) setBenchmarkError(true); });
    void refresh();
    const timer = window.setInterval(() => { void refresh(); }, 15000);
    return () => { active = false; window.clearInterval(timer); };
  }, [kind, environment]);
  const displayedRuns = kind !== "js" ? benchmarkRuns : runs;
  const labels = useRunLabels(runs.length);
  const { active, recent } = useMemo(() => {
    const q = query.trim().toLowerCase();
    const newestFirst = [...displayedRuns].sort((a, b) => (b.started_at ?? "").localeCompare(a.started_at ?? ""));
    const shown = newestFirst.filter((run) => !q || `${titleOf(run)} ${labels[run.run_id]?.label ?? ""} ${(labels[run.run_id]?.tags ?? []).join(" ")} ${run.run_id} ${run.model ?? ""}`.toLowerCase().includes(q));
    return { active: shown.filter((run) => isActiveRunStatus(run.status)), recent: shown.filter((run) => !isActiveRunStatus(run.status)).slice(0, RECENT_SHOWN) };
  }, [displayedRuns, query, titleOf, labels]);
  const stop = async (run: PageRun) => {
    if (await confirm({ title: t("이 Run을 중단할까요?"), description: t("에이전트가 지금 하던 호출까지만 마치고 멈춥니다. 다시 실행하려면 새 Run으로 시작해야 합니다."), confirmLabel: t("중단"), destructive: true })) onStop(run);
  };
  const row = (run: PageRun) => {
    const live = isActiveRunStatus(run.status);
    const progress = live ? stepProgress(run.step ?? run.steps ?? 0, run.max_steps) : null;
    return (
      <li key={run.run_id} className="group relative">
        <button type="button" onClick={() => onOpen(run.run_id)} aria-current={run.run_id === openRunId ? "page" : undefined} className={cn("flex w-full items-start gap-2.5 rounded-lg border-0 bg-transparent px-2.5 py-2 text-left shadow-none transition-colors hover:bg-accent", run.run_id === openRunId && "bg-muted")}>
          <span className="mt-0.5"><Mark run={run} /></span>
          <span className="min-w-0 flex-1">
            <span className="block truncate text-sm font-medium">{labels[run.run_id]?.label || titleOf(run)}</span>
            <span className="block truncate text-xs text-muted-foreground">{[...(labels[run.run_id]?.tags ?? []).map((tag) => `#${tag}`), run.model, run.started_at ? formatRelativeTime(run.started_at) : null].filter(Boolean).join(" · ")}</span>
            {progress != null && <span className="mt-1.5 block"><Progress percentage={progress} /></span>}
          </span>
        </button>
        {live && kind === "js" && <button type="button" aria-label={t("중단")} onClick={() => void stop(run)} className="absolute right-2 top-2 grid size-6 place-items-center rounded-md border-0 bg-card p-0 text-destructive opacity-0 shadow-none transition-opacity hover:bg-destructive/10 focus-visible:opacity-100 group-hover:opacity-100"><Square className="size-3 fill-current" /></button>}
      </li>
    );
  };
  const section = (label: string, items: PageRun[]) => items.length > 0 && (
    <section className="space-y-1">
      <h2 className="m-0 px-2.5 text-xs font-medium text-muted-foreground">{label}</h2>
      <ul className="m-0 list-none space-y-0.5 p-0">{items.map(row)}</ul>
    </section>
  );
  return (
    <aside aria-label={t("Run 목록")} className="hidden w-64 shrink-0 flex-col gap-3 border-r border-border bg-card p-3 lg:flex">
      <div className="shrink-0"><KitButton appearance="secondary" label={t("새 Run")} onClick={onNew} style={{ width: "100%" }} /></div>
      <div className="shrink-0"><KitSearch value={query} onChange={(_event: unknown, change: { value: string }) => setQuery(change.value)} placeholder={t("Run 검색")} aria-label={t("Run 검색")} /></div>
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto">
        {kind !== "js" && benchmarkError && <p className="m-0 px-2.5 text-xs text-destructive">벤치마크 Run 기록을 불러오지 못했습니다.</p>}
        {section(t("진행 중"), active)}
        {section(t("최근"), recent)}
        {active.length === 0 && recent.length === 0 && <p className="m-0 px-2.5 py-6 text-center text-xs text-muted-foreground">{query ? t("조건에 맞는 Run이 없습니다") : t("아직 Run이 없습니다")}</p>}
      </div>
    </aside>
  );
}
