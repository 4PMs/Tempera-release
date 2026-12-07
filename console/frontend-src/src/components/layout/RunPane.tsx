import { useEffect, useMemo, useState } from "react";
import { api } from "../../api/client";
import { benchmarkPageRun } from "../run-analysis/benchmarkRuns";
import type { BenchmarkKind } from "../benchmark-workers/benchmarkResult";
import { useEnvironment } from "../../app/environment";
import { useRunLabels } from "../live/useRunLabels";
import { ChevronRight, CircleCheck, Zap, CircleStop, CircleX, Ellipsis, LoaderCircle, Square } from "@/components/ui/icons";
import { toast } from "sonner";
import { Button as ShadButton } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/shadcn/dialog";
import { AGENT_LABELS, agentsOf, type AgentEvent } from "./runAgents";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Dropdown, Menu, Progress, Search as KitSearch } from "@/components/ui/kit";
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

/** The agents a Run has used, as a folder under its row: each opens the Run; the one that acted last carries the filled mark. A Run going now is read again. */
function AgentList({ run, onOpen }: { run: PageRun; onOpen: () => void }) {
  const [events, setEvents] = useState<AgentEvent[] | null | "failed">(null);
  const live = isActiveRunStatus(run.status);
  useEffect(() => {
    let current = true;
    const load = () => api.getAgentEvents(run.run_id).then((body) => { if (current) setEvents(body.events ?? []); }).catch(() => { if (current) setEvents((now) => now ?? "failed"); });
    void load();
    const timer = live ? window.setInterval(() => { void load(); }, 4000) : undefined;
    return () => { current = false; if (timer) window.clearInterval(timer); };
  }, [run.run_id, live]);
  const note = (text: string) => <p className="m-0 px-2 py-1.5 text-xs text-muted-foreground">{text}</p>;
  if (events === null) return note(t("불러오는 중…"));
  if (events === "failed") return note(t("에이전트 기록을 불러오지 못했습니다"));
  const { ids, latest } = agentsOf(events);
  if (ids.length === 0) return note(t("에이전트 기록이 없습니다"));
  return (
    <ul className="m-0 list-none p-0 pb-2 pl-5">
      {ids.map((id) => (
        <li key={id}>
          <button type="button" title={t("이 세션 열기")} onClick={onOpen} className="flex w-full min-w-0 items-center gap-2 rounded-md border-0 bg-transparent px-2 py-1.5 text-left text-[13px] shadow-none hover:bg-accent">
            <i className={cn("size-1.5 shrink-0 rounded-full border-[1.5px]", id === latest ? "border-foreground bg-foreground" : "border-muted-foreground")} aria-hidden />
            <span className="min-w-0 flex-1 truncate">{AGENT_LABELS[id] ?? id}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}

/** The name a Run shows in lists; empty brings back the one made from the request. */
function RenameRunDialog({ run, current, onClose, onSaved }: { run: PageRun | null; current: string; onClose: () => void; onSaved: () => void }) {
  const [value, setValue] = useState(current);
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (run) setValue(current); }, [run, current]);
  const save = async () => {
    if (!run) return;
    setBusy(true);
    try { await api.renameRun(run.run_id, value); onSaved(); onClose(); }
    catch (error) { toast.error(error instanceof Error && error.message ? error.message : t("이름을 바꾸지 못했습니다.")); }
    finally { setBusy(false); }
  };
  return (
    <Dialog open={run !== null} onOpenChange={(open) => { if (!open) onClose(); }}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader><DialogTitle className="m-0">{t("Run 이름 변경")}</DialogTitle></DialogHeader>
        <form className="grid gap-3" onSubmit={(event) => { event.preventDefault(); void save(); }}>
          <Input autoFocus maxLength={80} autoComplete="off" value={value} onChange={(event) => setValue(event.target.value)} placeholder={t("목록에서 이 Run을 알아보기 쉬운 이름")} aria-label={t("Run 이름")} />
          <p className="m-0 text-xs text-muted-foreground">{t("비워 두면 요청 내용으로 자동 지정됩니다.")}</p>
          <DialogFooter>
            <ShadButton type="button" variant="outline" onClick={onClose}>{t("취소")}</ShadButton>
            <ShadButton type="submit" disabled={busy}>{t("저장")}</ShadButton>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

/**
 * The second pane of the Run page, in the manner of a chat app's conversation list (Open WebUI, chatbot-ui): a new-Run button and a search
 * on top, then the Runs going now and the ones that ended lately. Pressing one opens it beside the list; the stop button shows on hover.
 */
export function RunPane({ runs, kind = "js", openRunId, titleOf, onNew, onQuick, onOpen, onStop, onDelete }: { runs: PageRun[]; kind?: "js" | BenchmarkKind; openRunId?: string; titleOf: (run: PageRun) => string; onNew: () => void; onQuick: () => void; onOpen: (runId: string) => void; onStop: (run: PageRun) => void; onDelete: (run: PageRun) => void | Promise<unknown> }) {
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
  const [renamed, setRenamed] = useState(0);
  const [renaming, setRenaming] = useState<PageRun | null>(null);
  const [unfolded, setUnfolded] = useState<Set<string>>(() => new Set(openRunId ? [openRunId] : []));
  useEffect(() => { if (openRunId) setUnfolded((current) => current.has(openRunId) ? current : new Set(current).add(openRunId)); }, [openRunId]);
  const toggle = (runId: string) => setUnfolded((current) => { const next = new Set(current); if (!next.delete(runId)) next.add(runId); return next; });
  const labels = useRunLabels(`${runs.length}:${renamed}`);
  const { active, recent } = useMemo(() => {
    const q = query.trim().toLowerCase();
    const newestFirst = [...displayedRuns].sort((a, b) => (b.started_at ?? "").localeCompare(a.started_at ?? ""));
    const shown = newestFirst.filter((run) => !q || `${titleOf(run)} ${labels[run.run_id]?.label ?? ""} ${(labels[run.run_id]?.tags ?? []).join(" ")} ${run.run_id} ${run.model ?? ""}`.toLowerCase().includes(q));
    return { active: shown.filter((run) => isActiveRunStatus(run.status)), recent: shown.filter((run) => !isActiveRunStatus(run.status)).slice(0, RECENT_SHOWN) };
  }, [displayedRuns, query, titleOf, labels]);
  const stop = async (run: PageRun) => {
    if (await confirm({ title: t("이 Run을 중단할까요?"), description: t("에이전트가 지금 하던 호출까지만 마치고 멈춥니다. 다시 실행하려면 새 Run으로 시작해야 합니다."), confirmLabel: t("중단"), destructive: true })) onStop(run);
  };
  const remove = async (run: PageRun) => {
    if (await confirm({ title: t("Run 삭제"), description: t("이 Run을 삭제할까요?"), confirmLabel: t("삭제"), destructive: true })) await onDelete(run);
  };
  const row = (run: PageRun) => {
    const live = isActiveRunStatus(run.status);
    const own = kind === "js";
    const open = own && unfolded.has(run.run_id);
    const progress = live ? stepProgress(run.step ?? run.steps ?? 0, run.max_steps) : null;
    return (
      <li key={run.run_id} className="group relative">
        <button type="button" onClick={() => onOpen(run.run_id)} aria-current={run.run_id === openRunId ? "page" : undefined} className={cn("flex w-full items-start gap-2.5 rounded-lg border-0 bg-transparent py-2 text-left shadow-none transition-colors hover:bg-accent", own ? "pl-7 pr-8" : "px-2.5", own && live && "pr-14", run.run_id === openRunId && "bg-muted")}>
          <span className="mt-0.5"><Mark run={run} /></span>
          <span className="min-w-0 flex-1">
            <span className="block truncate text-sm font-medium">{labels[run.run_id]?.label || titleOf(run)}</span>
            <span className="block truncate text-xs text-muted-foreground" title={run.started_at ? new Date(run.started_at).toLocaleString() : undefined}>{[...(labels[run.run_id]?.tags ?? []).map((tag) => `#${tag}`), run.started_at ? formatRelativeTime(run.started_at) : null, run.model].filter(Boolean).join(" · ")}</span>
            {progress != null && <span className="mt-1.5 block"><Progress percentage={progress} /></span>}
          </span>
        </button>
        {own && <button type="button" aria-label={open ? t("에이전트 기록 접기") : t("에이전트 기록 펼치기")} aria-expanded={open} onClick={() => toggle(run.run_id)} className="absolute left-1 top-3 grid size-5 place-items-center rounded border-0 bg-transparent p-0 text-muted-foreground shadow-none hover:bg-accent"><ChevronRight className={cn("size-4 transition-transform", open && "rotate-90")} aria-hidden /></button>}
        {own && <div className="absolute right-1 top-2"><Dropdown align="end" toggle={<button type="button" aria-label={t("Run 메뉴")} aria-haspopup="menu" className="grid size-6 place-items-center rounded-md border-0 bg-transparent p-0 text-muted-foreground shadow-none hover:bg-accent"><Ellipsis className="size-4" aria-hidden /></button>}>
          <Menu>
            <Menu.Item onClick={() => setRenaming(run)}>{t("이름 변경")}</Menu.Item>
            <Menu.Item disabled={live} onClick={() => void remove(run)}>{t("삭제")}</Menu.Item>
          </Menu>
        </Dropdown></div>}
        {live && kind === "js" && <button type="button" aria-label={t("중단")} onClick={() => void stop(run)} className="absolute right-8 top-2 grid size-6 place-items-center rounded-md border-0 bg-card p-0 text-destructive opacity-0 shadow-none transition-opacity hover:bg-destructive/10 focus-visible:opacity-100 group-hover:opacity-100"><Square className="size-3 fill-current" /></button>}
        {open && <AgentList run={run} onOpen={() => onOpen(run.run_id)} />}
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
      <div className="flex shrink-0 gap-1.5">
        {kind === "js" ? (
          <>
            <ShadButton variant="outline" onClick={onNew} className="h-8 flex-1 text-sm">{t("새 Run")}</ShadButton>
            <ShadButton onClick={onQuick} className="h-8 flex-1 gap-1.5 text-sm"><Zap className="size-3.5 shrink-0" />{t("빠른 Run")}</ShadButton>
          </>
        ) : (
          <ShadButton variant="outline" onClick={onNew} className="h-8 w-full text-sm">{t("새 Run")}</ShadButton>
        )}
      </div>
      <div className="shrink-0"><KitSearch value={query} onChange={(_event: unknown, change: { value: string }) => setQuery(change.value)} placeholder={t("Run 검색")} aria-label={t("Run 검색")} /></div>
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto">
        {kind !== "js" && benchmarkError && <p className="m-0 px-2.5 text-xs text-destructive">벤치마크 Run 기록을 불러오지 못했습니다.</p>}
        {section(t("진행 중"), active)}
        {section(t("최근"), recent)}
        {active.length === 0 && recent.length === 0 && <p className="m-0 px-2.5 py-6 text-center text-xs text-muted-foreground">{query ? t("조건에 맞는 Run이 없습니다") : t("아직 Run이 없습니다")}</p>}
      </div>
      <RenameRunDialog run={renaming} current={renaming ? labels[renaming.run_id]?.label || titleOf(renaming) : ""} onClose={() => setRenaming(null)} onSaved={() => setRenamed((n) => n + 1)} />
    </aside>
  );
}
