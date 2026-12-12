import { useEffect, useMemo, useState } from "react";
import { api } from "../../api/client";
import { benchmarkPageRun } from "../run-analysis/benchmarkRuns";
import type { BenchmarkKind } from "../benchmark-workers/benchmarkResult";
import { useEnvironment } from "../../app/environment";
import { useRunLabels } from "../live/useRunLabels";
import { CircleCheck, Zap, CircleStop, CircleX, Ellipsis, LoaderCircle, Square } from "@/components/ui/icons";
import { toast } from "sonner";
import { Button as ShadButton } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/shadcn/dialog";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Dropdown, Menu, Progress, Search as KitSearch } from "@/components/ui/kit";
import { confirm } from "@/components/ui/confirm";
import { isActiveRunStatus } from "../../constants/status";
import { formatRelativeTime } from "../../utils/format";
import { loadSettings, saveSettings } from "../run-start/runSettings";
import type { PageRun } from "../run-history/types";
import { stepProgress } from "../live/stageModel";

const RECENT_SHOWN = 12;

function Mark({ run }: { run: PageRun }) {
  if (isActiveRunStatus(run.status)) return <LoaderCircle className="size-4 shrink-0 animate-spin text-success" aria-hidden />;
  if (run.status === "stopped" || run.status === "interrupted") return <CircleStop className="size-4 shrink-0 text-muted-foreground" aria-hidden />;
  if (run.status === "failed" || run.status === "invalid") return <CircleX className="size-4 shrink-0 text-foreground" aria-hidden />;
  return <CircleCheck className="size-4 shrink-0 text-muted-foreground" aria-hidden />;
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
export function RunPane({ runs, kind = "js", openRunId, titleOf, onNew, onQuick, quickPending = false, onOpen, onStop, onDelete }: { runs: PageRun[]; kind?: "js" | BenchmarkKind; openRunId?: string; titleOf: (run: PageRun) => string; onNew: () => void; onQuick: () => void; /** A draft Run is being reserved: the button says so and cannot reserve a second one. */ quickPending?: boolean; onOpen: (runId: string) => void; onStop: (run: PageRun) => void; onDelete: (run: PageRun) => void | Promise<unknown> }) {
  const [query, setQuery] = useState("");
  // The 빠른 Run dialog: the Run has no step or time cap, so the only limit it can have is a token budget, and that is
  // the operator's choice — left empty, no limit is sent at all.
  const [quickOpen, setQuickOpen] = useState(false);
  const [quickLimit, setQuickLimit] = useState(() => loadSettings().quickTokenLimit);
  const startQuick = () => {
    saveSettings({ ...loadSettings(), quickTokenLimit: quickLimit });
    setQuickOpen(false);
    onQuick();
  };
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
  const labels = useRunLabels(`${runs.length}:${renamed}`);
  const { active, recent } = useMemo(() => {
    const q = query.trim().toLowerCase();
    const newestFirst = [...displayedRuns].sort((a, b) => (b.started_at ?? "").localeCompare(a.started_at ?? ""));
    const shown = newestFirst.filter((run) => !q || `${titleOf(run)} ${labels[run.run_id]?.label ?? ""} ${(labels[run.run_id]?.tags ?? []).join(" ")} ${run.run_id} ${run.model ?? ""}`.toLowerCase().includes(q));
    return { active: shown.filter((run) => isActiveRunStatus(run.status)), recent: shown.filter((run) => !isActiveRunStatus(run.status)).slice(0, RECENT_SHOWN) };
  }, [displayedRuns, query, titleOf, labels]);
  const stop = async (run: PageRun) => {
    if (await confirm({ title: t("이 Run을 중단할까요?"), description: t("에이전트가 지금 하던 호출까지만 마치고 멈춥니다. 이후 새 지시를 보내면 이어서 실행합니다."), confirmLabel: t("중단"), destructive: true })) onStop(run);
  };
  const remove = async (run: PageRun) => {
    if (await confirm({ title: t("Run 삭제"), description: t("이 Run을 삭제할까요?"), confirmLabel: t("삭제"), destructive: true })) await onDelete(run);
  };
  const row = (run: PageRun) => {
    const live = isActiveRunStatus(run.status);
    const own = kind === "js";
    const progress = live ? stepProgress(run.step ?? run.steps ?? 0, run.max_steps) : null;
    return (
      <li key={run.run_id} className="group relative">
        <button type="button" onClick={() => onOpen(run.run_id)} aria-current={run.run_id === openRunId ? "page" : undefined} className={cn("flex w-full items-start gap-2.5 rounded-lg border-0 bg-transparent px-2.5 py-2 text-left shadow-none transition-colors hover:bg-accent", own && "pr-8", own && live && "pr-14", run.run_id === openRunId && "bg-muted")}>
          <span className="mt-0.5"><Mark run={run} /></span>
          <span className="min-w-0 flex-1">
            <span className="block truncate text-sm font-medium">{labels[run.run_id]?.label || titleOf(run)}</span>
            <span className="block truncate text-xs text-muted-foreground" title={run.started_at ? new Date(run.started_at).toLocaleString() : undefined}>{[...(labels[run.run_id]?.tags ?? []).map((tag) => `#${tag}`), run.started_at ? formatRelativeTime(run.started_at) : null, run.model].filter(Boolean).join(" · ")}</span>
            {progress != null && <span className="mt-1.5 block"><Progress percentage={progress} /></span>}
          </span>
        </button>
        {own && <div className="absolute right-1 top-2"><Dropdown align="end" toggle={<button type="button" aria-label={t("Run 메뉴")} aria-haspopup="menu" className="grid size-6 place-items-center rounded-md border-0 bg-transparent p-0 text-muted-foreground shadow-none hover:bg-accent"><Ellipsis className="size-4" aria-hidden /></button>}>
          <Menu>
            <Menu.Item onClick={() => setRenaming(run)}>{t("이름 변경")}</Menu.Item>
            <Menu.Item disabled={live} onClick={() => void remove(run)}>{t("삭제")}</Menu.Item>
          </Menu>
        </Dropdown></div>}
        {live && kind === "js" && <button type="button" aria-label={t("중단")} onClick={() => void stop(run)} className="absolute right-8 top-2 grid size-6 place-items-center rounded-md border-0 bg-card p-0 text-destructive opacity-0 shadow-none transition-opacity hover:bg-destructive/10 focus-visible:opacity-100 group-hover:opacity-100"><Square className="size-3 fill-current" /></button>}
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
            <ShadButton onClick={() => { setQuickLimit(loadSettings().quickTokenLimit); setQuickOpen(true); }} disabled={quickPending} aria-busy={quickPending} className="h-8 flex-1 gap-1.5 text-sm">{quickPending ? <LoaderCircle className="size-3.5 shrink-0 animate-spin" aria-hidden /> : <Zap className="size-3.5 shrink-0" />}{t("빠른 Run")}</ShadButton>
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
      <Dialog open={quickOpen} onOpenChange={(open) => { if (!quickPending) setQuickOpen(open); }}>
        <DialogContent className="sm:max-w-sm">
          <DialogHeader>
            <DialogTitle>{t("빠른 Run")}</DialogTitle>
            <p className="m-0 text-sm text-muted-foreground">{t("첫 지시를 보내면 시작합니다. 토큰 제한은 비워 두면 두지 않습니다.")}</p>
          </DialogHeader>
          <label className="flex flex-col gap-1.5">
            <span className="text-xs font-medium">{t("토큰 제한")}</span>
            <Input inputMode="numeric" value={quickLimit} placeholder={t("제한 없음")} aria-label={t("토큰 제한")} maxLength={10}
              onChange={(event) => setQuickLimit(event.target.value.replace(/[^0-9]/g, "").slice(0, 9))} />
          </label>
          <DialogFooter>
            <ShadButton variant="outline" disabled={quickPending} onClick={() => setQuickOpen(false)}>{t("취소")}</ShadButton>
            <ShadButton disabled={quickPending} aria-busy={quickPending} onClick={startQuick}>{t("시작")}</ShadButton>
          </DialogFooter>
        </DialogContent>
      </Dialog>
      <RenameRunDialog run={renaming} current={renaming ? labels[renaming.run_id]?.label || titleOf(renaming) : ""} onClose={() => setRenaming(null)} onSaved={() => setRenamed((n) => n + 1)} />
    </aside>
  );
}
