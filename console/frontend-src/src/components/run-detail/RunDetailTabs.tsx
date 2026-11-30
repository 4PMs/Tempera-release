import { cn } from "@/lib/utils";
import { t } from "@/i18n";
import { RUN_DETAIL_TABS, type RunDetailTabId } from "./config";

const TAB_LABELS: Record<RunDetailTabId, string> = { trace: "이벤트 타임라인", findings: "RoE 위반·증거", packets: "패킷 캡처" };

export function RunDetailTabs({ active, onChange, counts }: { active: RunDetailTabId; onChange: (tab: RunDetailTabId) => void; counts?: Partial<Record<RunDetailTabId, number>> }) {
  return <nav className="run-detail-tabs flex gap-1 overflow-x-auto border-b border-border" aria-label={t("Run 상세 탭")} role="tablist">
    {RUN_DETAIL_TABS.map((tab) => {
      const on = active === tab.id;
      return <button key={tab.id} type="button" role="tab" aria-selected={on} tabIndex={on ? 0 : -1} onClick={() => onChange(tab.id)} className={cn("-mb-px flex items-center gap-1.5 whitespace-nowrap rounded-none border-0 border-b-2 bg-transparent px-4 py-2.5 text-sm shadow-none outline-none transition-colors focus-visible:bg-accent", on ? "border-primary font-medium text-foreground" : "border-transparent text-muted-foreground hover:text-foreground")}>
        {t(TAB_LABELS[tab.id])}
        {counts?.[tab.id] != null && <span className="rounded-full bg-secondary px-1.5 text-xs tabular-nums">{counts[tab.id]}</span>}
      </button>;
    })}
  </nav>;
}
