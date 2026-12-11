import { useMemo } from "react";
import { Label, Pie, PieChart } from "recharts";
import { t, useLang } from "@/i18n";
import { Panel } from "@/components/ui/panel";
import { NoRuns } from "./WidgetPending";
import { ChartContainer, type ChartConfig } from "@/components/ui/shadcn/chart";
import { ShareBar } from "./ShareBar";
import { severityCounts, SEVERITY_BUCKET_DOT, SEVERITY_BUCKET_LABEL, SEVERITY_BUCKET_ORDER, type SeverityBucket } from "./severityOutcome";
import type { PageRun } from "../run-history/types";

/** The same severity colours as the alerts and findings pages (tokens.md meanings): critical danger red, high warning orange, medium info blue, low a quiet grey; "none" and "pending" fainter still since they are not a severity at all. */
const FILL: Record<SeverityBucket, string> = {
  critical: "var(--destructive-solid)",
  high: "var(--warning-solid)",
  medium: "var(--info-solid)",
  low: "color-mix(in oklab, var(--muted-foreground) 40%, transparent)",
  none: "color-mix(in oklab, var(--muted-foreground) 20%, transparent)",
  pending: "color-mix(in oklab, var(--muted-foreground) 65%, transparent)",
};

/** How the Runs stand by what they turned up: the worst severity each one reported, as a donut with its legend. */
export function RunMixPanel({ runs, onStart }: { runs: PageRun[]; onStart?: () => void }) {
  const lang = useLang();
  // The severity bands are always listed so the legend keeps its shape; "none" and "pending" only when some Run is there.
  const rows = useMemo(() => severityCounts(runs).filter(({ key, count }) => count > 0 || SEVERITY_BUCKET_ORDER.indexOf(key) < 4).map(({ key, count }) => ({ key, name: t(SEVERITY_BUCKET_LABEL[key]), value: count, fill: FILL[key], tone: SEVERITY_BUCKET_DOT[key] })), [runs, lang]);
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
