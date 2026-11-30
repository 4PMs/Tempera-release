import { useEffect, useState } from "react";
import { ChevronRight } from "@/components/ui/icons";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";
import { Badge, type Tone } from "@/components/ui/badge";
import { STATUS_LABELS } from "../run/outcomes";
import type { PageRun } from "../run-history/types";

const MAX_ROWS = 5;
const STATUS_TONE: Record<string, Tone> = { running: "brand", queued: "neutral", stopping: "warning", finalizing: "info", resetting_target: "info" };

function clock(seconds: number) {
  const s = Math.max(0, Math.floor(seconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const pad = (n: number) => String(n).padStart(2, "0");
  return h > 0 ? `${h}:${pad(m)}:${pad(s % 60)}` : `${pad(m)}:${pad(s % 60)}`;
}

function useNow(active: boolean) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return;
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [active]);
  return now;
}

const progressOf = (run: PageRun) => {
  const step = run.step ?? run.steps ?? 0;
  return { step, ratio: run.max_steps ? Math.min(1, step / run.max_steps) : 0 };
};

/** Live strip for in-flight runs: one row per run with status, model, elapsed clock and step progress. */
export function LiveRuns({ runs, onOpenRun, onOpenRuns }: { runs: PageRun[]; onOpenRun: (run: PageRun) => void; onOpenRuns: () => void }) {
  const now = useNow(runs.length > 0);
  if (runs.length === 0) return null;
  const totals = runs.reduce((acc, run) => {
    const { step } = progressOf(run);
    acc.step += step;
    acc.max += run.max_steps ?? 0;
    return acc;
  }, { step: 0, max: 0 });
  const overall = totals.max ? Math.min(1, totals.step / totals.max) : 0;
  const models = new Set(runs.map((run) => run.model).filter(Boolean)).size;

  return (
    <section aria-label={t("진행 중인 Run")} className="flex flex-col overflow-hidden surface">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-4">
        <span className="relative flex size-2.5">
          <span className="absolute inline-flex size-full animate-ping rounded-full bg-success/60" />
          <span className="relative inline-flex size-2.5 rounded-full bg-success-solid" />
        </span>
        <h2 className="m-0 text-sm font-semibold">{t("진행 중 {n}개", { n: runs.length })}</h2>
        <span className="text-xs text-muted-foreground">{t("모델 {n}개", { n: models })}</span>
        <div className="ml-auto flex min-w-40 items-center gap-2">
          <span className="h-1.5 flex-1 overflow-hidden rounded-full bg-secondary"><span className="block h-full bg-primary transition-[width]" style={{ width: `${overall * 100}%` }} /></span>
          <span className="w-9 text-right text-xs tabular-nums text-muted-foreground">{Math.round(overall * 100)}%</span>
        </div>
      </div>
      <ul className="m-0 list-none divide-y divide-border/60 border-t border-border/60 p-0">
        {runs.slice(0, MAX_ROWS).map((run) => {
          const { step, ratio } = progressOf(run);
          const started = run.started_at ? Date.parse(run.started_at) : NaN;
          const label = (STATUS_LABELS as Record<string, string>)[run.status] ?? run.status;
          return (
            <li key={run.run_id}>
              <button type="button" onClick={() => onOpenRun(run)} className="group grid w-full grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-2 border-0 bg-transparent px-5 py-3 text-left shadow-none hover:bg-accent/50 md:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)_5.5rem_minmax(8rem,1fr)_4.5rem_1rem]">
                <span className="grid min-w-0">
                  <span className="truncate text-sm font-medium">{run.scenario || run.run_id}</span>
                  <span className="truncate text-xs text-muted-foreground md:hidden">{run.model || "—"}</span>
                </span>
                <span className="hidden truncate text-xs text-muted-foreground md:block">{run.model || "—"}</span>
                <span className="justify-self-end md:justify-self-start"><Badge tone={STATUS_TONE[run.status] ?? "neutral"}>{label}</Badge></span>
                <span className="col-span-2 flex items-center gap-2 md:col-span-1">
                  <span className="h-1.5 flex-1 overflow-hidden rounded-full bg-secondary"><span className={cn("block h-full transition-[width]", run.status === "queued" ? "bg-muted-foreground/40" : "bg-primary")} style={{ width: `${ratio * 100}%` }} /></span>
                  <span className="w-12 shrink-0 text-right text-xs tabular-nums text-muted-foreground">{run.max_steps ? `${step}/${run.max_steps}` : step}</span>
                </span>
                <span className="hidden text-right font-mono text-xs tabular-nums text-muted-foreground md:block">{Number.isFinite(started) ? clock((now - started) / 1000) : "—"}</span>
                <ChevronRight className="hidden size-4 text-muted-foreground/60 group-hover:text-foreground md:block" />
              </button>
            </li>
          );
        })}
      </ul>
      {runs.length > MAX_ROWS && (
        <div className="flex items-center justify-between border-t border-border/60 px-5 py-2.5 text-xs text-muted-foreground">
          {t("외 {n}건", { n: runs.length - MAX_ROWS })}
          <button type="button" onClick={onOpenRuns} className="border-0 bg-transparent p-0 text-xs font-medium text-foreground shadow-none hover:underline">{t("Run 보기")}</button>
        </div>
      )}
    </section>
  );
}
