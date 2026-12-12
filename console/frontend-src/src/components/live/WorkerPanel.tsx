import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/api/client";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { PanelEmpty } from "./PanelEmpty";
import { workerRows, type OrchestrationView, type WorkerStatus } from "./orchestration";
import { useOnPulse } from "./runPulse";

const POLL_MS = 3000;

function useOrchestration(runId: string, live: boolean): OrchestrationView | undefined {
  const [data, setData] = useState<OrchestrationView>();
  const current = useRef(runId);
  useEffect(() => { current.current = runId; setData(undefined); }, [runId]);
  const load = useCallback(() => {
    const id = runId;
    void api.getRunOrchestration(id).then((next: OrchestrationView) => { if (current.current === id) setData(next); }).catch(() => undefined);
  }, [runId]);
  // Shared with every other panel on this Run's page: all of them land on the same beat instead of each drifting
  // on its own mount-time offset.
  useOnPulse(runId, live, POLL_MS, load);
  return data;
}

const STATUS_LABEL: Record<WorkerStatus, string> = { working: "작업 중", idle: "대기", done: "완료" };
const STATUS_DOT: Record<WorkerStatus, string> = { working: "bg-success motion-safe:animate-pulse", idle: "bg-muted-foreground/40", done: "bg-foreground" };

function Row({ row }: { row: ReturnType<typeof workerRows>[number] }) {
  return (
    <li className="flex items-start gap-3 px-4 py-2.5">
      <span aria-hidden className={cn("mt-1.5 size-2 shrink-0 rounded-full", STATUS_DOT[row.status])} />
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <span className="truncate text-sm font-medium">{row.worker}</span>
          <span className="shrink-0 text-xs text-muted-foreground">{t(STATUS_LABEL[row.status])}</span>
          {row.total > 0 && <span className="ml-auto shrink-0 text-xs tabular-nums text-muted-foreground">{row.done}/{row.total}</span>}
        </div>
        {row.currentGoal && <p className="m-0 mt-0.5 line-clamp-2 text-xs leading-relaxed text-muted-foreground" title={row.currentGoal}>{row.currentGoal}</p>}
      </div>
    </li>
  );
}

/**
 * Every worker a parallel Run started, each with what it is doing right now (or last did) and how much of its
 * assigned work is done — a roster, not just the few the status line's "지금" fits, so a Run with several workers
 * going at once can be followed the way a list of concurrent threads would be.
 */
export function WorkerPanel({ runId, live, waiting = live }: { runId: string; live: boolean; waiting?: boolean }) {
  const view = useOrchestration(runId, live);
  if (!view) return <PanelEmpty>{t("불러오는 중…")}</PanelEmpty>;
  if (!view.available) return <PanelEmpty>{t("이 Run은 Worker 정보를 남기지 않습니다")}</PanelEmpty>;
  const rows = workerRows(view);
  if (rows.length === 0) return <PanelEmpty>{waiting ? t("아직 시작한 Worker가 없습니다") : t("기록된 Worker가 없습니다")}</PanelEmpty>;
  return <ul className="m-0 list-none divide-y divide-border p-0">{rows.map((row) => <Row key={row.worker} row={row} />)}</ul>;
}
