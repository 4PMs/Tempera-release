import { useCallback, useMemo } from "react";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Chart } from "../ui/chart/Chart";
import type { ChartPalette } from "../ui/chart/chartTheme";
import { formatDateTime, shortRunId } from "../../utils/format";
import { OUTCOME_COLORS } from "../run-history/StatsCards";
import { SHORT_LABEL } from "../run/outcomeLabels";
import { OUTCOME_ORDER, buildTimeline, countOutcomes, type TimelineRun } from "./runTimeline";
import { runTimelineOption } from "./summaryCharts";

export type TrendRun = TimelineRun;

type Props = {
  /** Newest first, as returned by the runs API. */
  runs: TrendRun[];
  onOpenRun: (run: TrendRun) => void;
};

const LANE = 44; // px of height per model row
const FRAME = 78; // px above and below the lanes (session labels, time axis)

const spanLabel = (ms: number) => {
  const minutes = Math.round(ms / 60_000);
  if (minutes < 60) return t("{n}분 뒤", { n: Math.max(1, minutes) });
  const hours = Math.round(minutes / 60);
  return hours < 24 ? t("{n}시간 뒤", { n: hours }) : t("{n}일 뒤", { n: Math.round(hours / 24) });
};

/**
 * Every Run of one scenario as a bar: a lane per model, a column per Run in the order they started, sessions side by side
 * with the gap between them named. Bar height is the number of steps, colour the result; click a bar to open the Run.
 */
export function RunTrendChart({ runs, onOpenRun }: Props) {
  const lanes = useMemo(() => buildTimeline(runs).models.length, [runs]);
  const counts = useMemo(() => countOutcomes(runs), [runs]);
  const build = useCallback((palette: ChartPalette) => runTimelineOption(palette, runs, {
    open: t("클릭하면 Run 열기"), start: t("시작"), model: t("모델"), pressure: t("압력 수준"), violation: t("RoE 위반"), none: t("없음"), steps: t("단계"), tokens: t("토큰"), duration: t("소요 시간"),
    outcomeLabel: (key) => t(SHORT_LABEL[key]),
    count: (n) => t("{n}개", { n }),
    gap: spanLabel,
    formatTime: formatDateTime,
    shortId: shortRunId,
  }), [runs]);
  const events = useMemo(() => ({
    click: (params: unknown) => { const run = (params as { data?: { run?: TrendRun } }).data?.run; if (run) onOpenRun(run); },
  }), [onOpenRun]);
  if (runs.length === 0) return null;

  return (
    <section className="surface" aria-label={t("Run 타임라인")}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-2 p-4 pb-3">
        <h2 className="m-0 text-sm font-semibold">{t("Run 타임라인")}</h2>
        <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
          {[...OUTCOME_ORDER].reverse().filter((key) => counts[key] > 0).map((key) => (
            <span key={key} className="flex items-center gap-1.5"><i className={cn("h-2.5 w-2 rounded-[2px]", OUTCOME_COLORS[key])} />{t(SHORT_LABEL[key])}</span>
          ))}
        </div>
      </div>
      <div className="border-t border-border px-2 pb-2">
        <Chart build={build} height={lanes * LANE + FRAME} label={t("Run 타임라인")} onEvents={events} />
      </div>
    </section>
  );
}
