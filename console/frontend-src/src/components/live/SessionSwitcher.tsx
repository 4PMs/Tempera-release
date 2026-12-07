import { useEffect, useMemo, useState } from "react";
import { t } from "@/i18n";
import { Segmented } from "@/components/ui/segmented";
import { api } from "../../api/client";
import { groupSessions, readPage, sessionLabel, summaryOf, type AgentRecord } from "./sessions";

const POLL_MS = 2500;
const SHOWN = 80;

/**
 * Above the feed: the Planner, the main agent and each Worker as its own list. A Run with several Workers reads as one shuffled feed;
 * this looks at one session at a time, grouped the way the finished Run's analysis groups them. It follows the Run while it is live.
 */
export function SessionSwitcher({ runId, live }: { runId: string; live: boolean }) {
  const [records, setRecords] = useState<AgentRecord[]>([]);
  const [chosen, setChosen] = useState<string | null>(null);

  useEffect(() => {
    setRecords([]); setChosen(null);
    let active = true;
    let cursor = 0;
    let busy = false;
    let timer: number | undefined;
    const poll = async () => {
      if (busy) return;
      busy = true;
      try {
        const page = readPage(await api.getAgentEventsPage(runId, cursor), cursor);
        cursor = page.cursor;
        if (active && page.records.length) setRecords((current) => current.concat(page.records));
      } catch { /* the next tick asks again; the feed's own banner reports the connection */ }
      busy = false;
      if (active && live) timer = window.setTimeout(() => void poll(), POLL_MS);
    };
    void poll();
    return () => { active = false; window.clearTimeout(timer); };
  }, [runId, live]);

  const sessions = useMemo(() => groupSessions(records), [records]);
  const selected = sessions.some(([key]) => key === chosen) ? chosen : sessions[0]?.[0] ?? null;
  const rows = (sessions.find(([key]) => key === selected)?.[1] ?? []).slice(-SHOWN);
  return (
    <div className="shrink-0 px-4 pt-3">
      {sessions.length > 0
        ? <Segmented label={t("세션")} size="sm" value={selected ?? ""} onChange={setChosen} options={sessions.map(([key, list]) => ({ value: key, label: sessionLabel(key, t), count: list.length }))} />
        : <p className="m-0 text-xs text-muted-foreground">{t("세션을 기다리는 중")}</p>}
      {sessions.length > 0 && <div className="mt-2 max-h-40 overflow-y-auto rounded-lg border border-border">
        {rows.length === 0
          ? <p className="m-0 px-2 py-2 text-xs text-muted-foreground">{t("아직 이 세션의 기록이 없습니다")}</p>
          : rows.map((record, index) => (
            <div key={index} className="flex gap-2 border-b border-border px-2 py-1 text-xs last:border-b-0">
              <span className="shrink-0 whitespace-nowrap tabular-nums text-muted-foreground">{record.timestamp ? new Date(record.timestamp).toLocaleTimeString() : ""}</span>
              <span className="min-w-0 flex-1 truncate" title={summaryOf(record)}>{summaryOf(record)}</span>
            </div>
          ))}
      </div>}
    </div>
  );
}
