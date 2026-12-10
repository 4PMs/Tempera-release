import { Play, Search } from "@/components/ui/icons";
import { t } from "@/i18n";
import { SidebarTrigger } from "@/components/ui/sidebar/sidebar";
import { Button } from "@/components/ui/kit";
import { EnvironmentHealth } from "../EnvironmentHealth";
import { NotificationBell } from "./NotificationBell";
import { TimeRangeControl } from "./TimeRangeControl";
import type { PageRun } from "../run-history/types";

type Props = {
  /** The page name the sidebar shows; screen readers get it as the page's h1. */
  pageHeading?: string;
  runningCount: number;
  activeRuns: PageRun[];
  batchProgress: { completed: number; total: number } | null;
  onOpenRuns: () => void;
  onOpenRun: (runId: string) => void;
  onOpenAlerts: (rule?: string) => void;
  onOpenPalette: () => void;
  onOpenStart: () => void;
};

/** The bar above the page (shadcn-admin's Header): the sidebar toggle, search, and the utilities. It names no page; the active sidebar row does. */
export function AppHeader({ pageHeading, runningCount, activeRuns, batchProgress, onOpenRuns, onOpenRun, onOpenAlerts, onOpenPalette, onOpenStart }: Props) {
  return (
    <header className="sticky top-0 z-40 flex h-12 shrink-0 items-center gap-2 border-b border-border bg-background px-3">
      {pageHeading && <><h1 className="sr-only">{t(pageHeading)}</h1><h2 className="sr-only">{t("페이지 내용")}</h2></>}
      <SidebarTrigger aria-label={t("사이드바 열기·접기")} className="size-9 md:size-7" />
      <div className="mx-1 h-4 w-px bg-border" aria-hidden />
      <Button appearance="subtle" className="h-9 md:h-[30px]" icon={<Search size={14} />} aria-label={t("검색 열기")} label={<span className="hidden sm:inline">Ctrl K</span>} onClick={onOpenPalette} />
      <div className="ml-auto flex shrink-0 items-center gap-2">
        <TimeRangeControl />
        <EnvironmentHealth runningCount={runningCount} activeRuns={activeRuns} batchProgress={batchProgress} onOpenRuns={onOpenRuns} onOpenRun={onOpenRun} />
        <NotificationBell refreshKey={activeRuns.map((run) => `${run.run_id}:${run.status}`).join(",")} onOpenAlerts={onOpenAlerts} onOpenRun={onOpenRun} />
        <Button appearance="primary" className="size-9 p-0 md:size-7" icon={<Play aria-hidden />} aria-label={t("팬테스팅 시작")} title={t("팬테스팅 시작")} onClick={onOpenStart} />
      </div>
    </header>
  );
}
