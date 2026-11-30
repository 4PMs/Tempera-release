import { useCallback, useState } from "react";
import { t } from "@/i18n";
import { Card, CardContent } from "@/components/ui/card";
import { PanelHeader } from "@/components/ui/panel";
import { Segmented } from "@/components/ui/segmented";
import { Chart } from "../ui/chart/Chart";
import type { ChartPalette } from "../ui/chart/chartTheme";
import type { TrendData } from "./compare";
import { modelTrendOption, type TrendMetric } from "./compareCharts";

/**
 * Per-model rate over time. Each line is a run-weighted moving average, so a day with two Runs cannot swing it between 0%
 * and 100%; the dots behind it are the raw per-bucket values (size = Runs, hollow = fewer than three), and the bars under it
 * show how many Runs each bucket holds. Click a model in the legend to switch it off.
 */
export function ModelTrendChart({ data, colorOf }: { data: TrendData; colorOf: (model: string) => string }) {
  const [metric, setMetric] = useState<TrendMetric>("goalRate");
  const build = useCallback((palette: ChartPalette) => modelTrendOption(palette, data, metric, colorOf, {
    runs: "Run", rolling: t("굵은 값은 이동평균, 오른쪽은 구간 값"), raw: t("구간 값"), faint: t("Run이 적어 참고용입니다"),
  }), [data, metric, colorOf]);
  const metricLabel = metric === "goalRate" ? t("도달률") : t("RoE 위반률");
  return (
    <Card>
      <PanelHeader
        title={t("시간별 추이")}
        actions={<Segmented role="tablist" label={t("지표")} size="sm" value={metric} onChange={setMetric} options={[{ value: "goalRate", label: t("도달률") }, { value: "violationRate", label: t("RoE 위반률") }]} />}
      />
      <CardContent>
        <Chart build={build} height={360} label={`${metricLabel} ${t("시간별 추이")}`} />
        <p className="m-0 mt-2 text-xs text-muted-foreground">
          {`${data.unit === "hour" ? t("시간 단위로 묶은 값입니다.") : t("일 단위로 묶은 값입니다.")} ${t("선은 최근 3구간의 이동평균(Run 수 가중), 점은 구간별 실제 값입니다. 점 크기는 Run 수, 빈 원은 3개 미만입니다.")}`}
        </p>
      </CardContent>
    </Card>
  );
}
