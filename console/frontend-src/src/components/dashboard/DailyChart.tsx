import { memo, useCallback } from "react";
import { t } from "@/i18n";
import { Chart } from "../ui/chart/Chart";
import type { ChartPalette } from "../ui/chart/chartTheme";
import type { OutcomeKey } from "../run/outcomes";
import { dailyOutcomesOption } from "./chartOptions";
import type { DayBucket } from "./stats";

/** Stacked daily outcomes: a bar per day split by result, with a tooltip and a legend of the results that occur. */
export const DailyChart = memo(function DailyChart({ days, order, labels }: {
  days: DayBucket[];
  order: OutcomeKey[];
  labels: Record<OutcomeKey, string>;
}) {
  const build = useCallback((palette: ChartPalette) => dailyOutcomesOption(palette, days, order, labels), [days, order, labels]);
  if (days.length === 0) return <p className="m-auto py-16 text-sm text-muted-foreground">{t("기록된 Run이 없습니다.")}</p>;
  return <Chart build={build} height="100%" label={t("일별 결과 추이")} className="min-h-40 flex-1" />;
});
