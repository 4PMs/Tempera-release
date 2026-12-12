import { memo, useCallback } from "react";
import { t } from "@/i18n";
import { Chart } from "../ui/chart/Chart";
import type { ChartPalette } from "../ui/chart/chartTheme";
import { severityTrendOption } from "./chartOptions";
import type { SeverityBucketRow } from "./stats";

/** Stacked Runs by worst severity, one bar per bucket (day or hour), with a tooltip and a legend of the severities that occur. */
export const DailyChart = memo(function DailyChart({ buckets, label }: { buckets: SeverityBucketRow[]; label: string }) {
  const build = useCallback((palette: ChartPalette) => severityTrendOption(palette, buckets), [buckets]);
  if (buckets.length === 0) return <p className="m-auto py-16 text-sm text-muted-foreground">{t("기록된 Run이 없습니다.")}</p>;
  return <Chart build={build} height="100%" label={label} className="min-h-40 flex-1" />;
});
