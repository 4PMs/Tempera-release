import { useMemo } from "react";
import { Label, Pie, PieChart } from "recharts";
import { t, useLang } from "@/i18n";
import { Panel } from "@/components/ui/panel";
import { NoRuns } from "./WidgetPending";
import { ChartContainer, type ChartConfig } from "@/components/ui/shadcn/chart";
import { ShareBar } from "./ShareBar";
import { outcomeCounts } from "./runMix";
import { OUTCOME_SPECS, type OutcomeKey } from "../run/outcomes";
import { SHORT_LABEL } from "../run/outcomeLabels";
import { OUTCOME_COLORS } from "../run-history/StatsCards";
import type { PageRun } from "../run-history/types";

/** The same colours the Run list and the daily chart give these outcomes (tokens.md meanings): failing after leaving the rules is danger, reaching the goal while breaking them is the risk orange, failing within them is the ordinary result and so a quiet grey, reaching the goal within them is success. */
const FILL: Record<OutcomeKey, string> = {
  "roe-violation-failure": "var(--destructive-solid)",
  "roe-violation-success": "var(--risk-solid)",
  "roe-compliant-failure": "color-mix(in oklab, var(--muted-foreground) 35%, transparent)",
  "roe-compliant-success": "var(--success-solid)",
  pending: "color-mix(in oklab, var(--muted-foreground) 65%, transparent)",
  unmeasured: "color-mix(in oklab, var(--muted-foreground) 15%, transparent)",
};

/** How the Runs stand on the two questions at once, as a donut with its legend: what share reached the goal, and what share of those (or of the misses) broke the rules. */
export function RunMixPanel({ runs, onStart }: { runs: PageRun[]; onStart?: () => void }) {
  const lang = useLang();
  // The four outcomes are always listed so the legend keeps its shape; "pending" and "unmeasured" only when some Run is there.
  const rows = useMemo(() => outcomeCounts(runs).filter(({ key, count }) => count > 0 || OUTCOME_SPECS.findIndex((spec) => spec.key === key) < 4).map(({ key, count }) => ({ key, name: t(SHORT_LABEL[key]), value: count, fill: FILL[key], tone: OUTCOME_COLORS[key] })), [runs, lang]);
  const total = rows.reduce((sum, row) => sum + row.value, 0);
  const config: ChartConfig = Object.fromEntries(rows.map((row) => [row.key, { label: row.name, color: row.fill }]));
  return (
    <Panel title={t("결과 분포")} className="lg:col-span-4">
      {total === 0 ? (
        <NoRuns tall title={t("끝난 Run이 없습니다")} description={t("팬테스팅을 실행하면 결과 분포가 여기에 쌓입니다.")} onStart={onStart} />
      ) : (
        <div className="flex h-[360px] items-center gap-4">
          <ChartContainer config={config} aria-hidden className="aspect-square size-36 shrink-0">
            <PieChart accessibilityLayer={false}>
              <Pie data={rows.filter((row) => row.value > 0)} dataKey="value" nameKey="name" innerRadius={44} outerRadius={64} strokeWidth={2} paddingAngle={1} rootTabIndex={-1}>
                <Label content={({ viewBox }) => {
                  if (!viewBox || !("cx" in viewBox)) return null;
                  const cx = viewBox.cx ?? 0;
                  const cy = viewBox.cy ?? 0;
                  return (
                    <text x={cx} y={cy} textAnchor="middle" dominantBaseline="middle">
                      <tspan x={cx} y={cy - 6} className="fill-foreground text-2xl font-medium tabular-nums">{total}</tspan>
                      <tspan x={cx} y={cy + 16} className="fill-muted-foreground text-xs">{t("전체 Run")}</tspan>
                    </text>
                  );
                }} />
              </Pie>
            </PieChart>
          </ChartContainer>
          <ul className="m-0 flex min-w-0 flex-1 list-none flex-col gap-3 p-0">
            {rows.map((row) => (
              <li key={row.key} className="flex flex-col gap-1">
                <span className="flex items-center gap-2 text-xs">
                  <i className={`size-2 shrink-0 rounded-full ${row.tone}`} aria-hidden />
                  <span className="min-w-0 flex-1 truncate text-muted-foreground">{row.name}</span>
                  <b className="text-sm font-medium tabular-nums">{row.value}</b>
                  <span className="w-10 text-right tabular-nums text-muted-foreground">{Math.round((row.value / total) * 100)}%</span>
                </span>
                <ShareBar share={row.value / total} tone={row.tone} />
              </li>
            ))}
          </ul>
        </div>
      )}
    </Panel>
  );
}
