import { useMemo, useState } from "react";
import { t } from "@/i18n";
import { Message, TabBar, WaitSpinner } from "@/components/ui/kit";
import { PAGE_BODY } from "../layout/PageHeader";
import { STEP_STATUS_LABEL, type StepStatus } from "../attack/runsData";
import type { PageRun } from "../run-history/types";
import { EventSheet } from "./EventSheet";
import { EventTable } from "./EventTable";
import { summarizeEvents, type AgentEvent } from "./events";
import { useAgentEvents } from "./useAgentEvents";

const WINDOW_RUNS = 30;
const SHOWN = 100;
type StatusFilter = "all" | StepStatus;

/** Activity: what the red-team agents have just done, newest first, across the latest Runs. Status tabs carry the counts. */
export function ActivityPage({ runs, onOpenRun }: { runs: PageRun[]; onOpenRun: (runId: string) => void }) {
  const { events, loading, failed, runCount } = useAgentEvents(runs, WINDOW_RUNS);
  const [status, setStatus] = useState<StatusFilter>("all");
  const [open, setOpen] = useState<AgentEvent | null>(null);
  const summary = useMemo(() => summarizeEvents(events), [events]);
  const visible = useMemo(() => (status === "all" ? events : events.filter((event) => event.status === status)).slice(0, SHOWN), [events, status]);
  const tabs: Array<{ value: StatusFilter; label: string; count: number }> = [
    { value: "all", label: t("전체"), count: summary.total },
    ...(["violation", "goal", "blocked", "allowed"] as StepStatus[]).map((value) => ({ value, label: t(STEP_STATUS_LABEL[value]), count: summary[value] })),
  ];

  return (
    <main className="flex-1 overflow-y-auto" aria-label={t("에이전트 활동")}>
      <div className={`${PAGE_BODY} gap-3`}>
        <TabBar activeTabId={status} onChange={(_event, data) => setStatus(String(data.selectedTabId) as StatusFilter)}>
          {tabs.map((tab) => <TabBar.Tab key={tab.value} tabId={tab.value} label={`${tab.label} ${tab.count}`} />)}
        </TabBar>
        <div style={{ opacity: 0.7, fontSize: 12 }}>{t("최근 {n}개 Run 기준", { n: runCount })}</div>
        {loading && events.length === 0 ? <WaitSpinner size="large" />
          : failed ? <Message type="error">{t("이벤트를 불러오지 못했습니다.")}</Message>
          : visible.length === 0 ? <Message type="info">{events.length === 0 ? t("아직 기록된 에이전트 행동이 없습니다.") : t("이 상태의 이벤트가 없습니다.")}</Message>
          : <EventTable events={visible} selectedId={open?.id} onSelect={setOpen} />}
        <EventSheet event={open} onClose={() => setOpen(null)} onOpenRun={onOpenRun} />
      </div>
    </main>
  );
}
