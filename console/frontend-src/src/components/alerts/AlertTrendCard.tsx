import { useEffect, useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Tooltip, XAxis, YAxis } from "recharts";
import { t } from "@/i18n";
import { Card, CardAction, CardContent, CardHeader, CardTitle } from "@/components/ui/shadcn/card";
import { ChartContainer, type ChartConfig } from "@/components/ui/shadcn/chart";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/shadcn/select";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/shadcn/toggle-group";
import { cn } from "@/lib/utils";
import { ruleLabel, type RuleSeries, type RuleTrend, type Severity } from "./alertFeed";

type Range = "7" | "30" | "all";

const DAY = 86_400_000;
const RANGES: { value: Range; label: string }[] = [{ value: "all", label: "전체" }, { value: "30", label: "30일" }, { value: "7", label: "7일" }];
// Colour is severity, as everywhere in the console (tokens.md): the rule's worst severity. Rules of one severity are told apart by how strong the
// colour is, and every one is named in the legend, so colour is never the only way to read it.
const SEVERITY_COLOR: Record<Severity, string> = { critical: "var(--chart-red)", high: "var(--chart-orange)", low: "var(--chart-blue)", info: "var(--chart-gray)" };
const STRENGTH = [1, 0.62, 0.38, 0.24];

type TipProps = { active?: boolean; label?: string | number; payload?: Array<{ dataKey?: string | number; value?: number }> };

/**
 * The hover card of a day, as Apache Superset's time-series charts have it: the rules of that day from the most to the least, rules with none left
 * out, then the total, each rule also as a share of it. The number is what the bar says; the share tells which rule the day was about.
 */
function DayTip({ active, label, payload, series, strength }: TipProps & { series: RuleSeries[]; strength: Record<string, number> }) {
  if (!active || !payload?.length) return null;
  const rows = payload
    .map((entry) => ({ item: series.find((candidate) => candidate.key === entry.dataKey), value: Number(entry.value ?? 0) }))
    .filter((row): row is { item: RuleSeries; value: number } => row.item != null && row.value > 0)
    .sort((a, b) => b.value - a.value);
  if (rows.length === 0) return null;
  const total = rows.reduce((sum, row) => sum + row.value, 0);
  return (
    <div className="min-w-48 rounded-lg border border-border bg-background px-3 py-2 text-xs shadow-xl">
      <div className="mb-1.5 font-medium">{String(label).slice(5)}</div>
      <ul className="m-0 grid list-none gap-1 p-0">
        {rows.map(({ item, value }) => (
          <li key={item.key} className="flex items-center gap-2">
            <i className="size-2.5 shrink-0 rounded-sm" style={{ background: SEVERITY_COLOR[item.severity], opacity: strength[item.key] }} aria-hidden />
            <span className="min-w-0 flex-1 truncate">{t(ruleLabel(item.ruleId))}</span>
            <span className="tabular-nums">{value}</span>
            <span className="w-9 text-right tabular-nums text-muted-foreground">{Math.round((value / total) * 100)}%</span>
          </li>
        ))}
      </ul>
      {rows.length > 1 && <div className="mt-1.5 flex items-center justify-between border-t border-border pt-1.5 font-medium"><span>{t("합계")}</span><span className="tabular-nums">{total}</span></div>}
    </div>
  );
}

/**
 * Alerts per day stacked by the rule that raised them, the largest at the bottom as in Superset: the legend names the rules and a click hides or
 * shows one. Passive information rules start hidden, while actual Agent tool execution is visible because it is the primary activity metric.
 * The range counts back from the latest alert, not from today,
 * so an old evidence set is not shown empty.
 */
export function AlertTrendCard({ trend }: { trend: RuleTrend }) {
  const [range, setRange] = useState<Range>("all");
  // The bars grow once when the chart first shows; a filter or a legend click then changes them without growing them again.
  const [settled, setSettled] = useState(false);
  useEffect(() => { const timer = window.setTimeout(() => setSettled(true), 900); return () => window.clearTimeout(timer); }, []);
  // Rules the reader flipped from how they start; passive information rules start off, but tool execution starts on.
  const [flipped, setFlipped] = useState<Set<string>>(new Set());
  const on = (ruleId: string, severity: string) => (severity === "info" && ruleId !== "agent.tool_execution") === flipped.has(ruleId);
  // The rule whose legend entry is under the pointer: the others fade, as in Superset's legend.
  const [lit, setLit] = useState<string | null>(null);
  const flip = (ruleId: string) => setFlipped((current) => { const next = new Set(current); if (!next.delete(ruleId)) next.add(ruleId); return next; });

  const shown = useMemo(() => {
    const { days, series } = trend;
    if (days.length === 0) return days;
    // Every day from the first to the last, a day without alerts being a real zero: bars between two sparse days would hide the gap.
    const byDate = new Map(days.map((day) => [String(day.date), day]));
    const first = Date.parse(String(days[0].date));
    const last = Date.parse(String(days[days.length - 1].date));
    const from = range === "all" ? first : Math.max(first, last - (Number(range) - 1) * DAY);
    const filled: Array<Record<string, string | number>> = [];
    for (let at = from; at <= last; at += DAY) {
      const date = new Date(at).toISOString().slice(0, 10);
      filled.push(byDate.get(date) ?? { date, ...Object.fromEntries(series.map((item) => [item.key, 0])) });
    }
    return filled;
  }, [trend, range]);
  // How strong each rule's colour is: its place among the rules of the same severity.
  const strength = useMemo(() => {
    const seen: Partial<Record<Severity, number>> = {};
    return Object.fromEntries(trend.series.map((item) => { const rank = seen[item.severity] ?? 0; seen[item.severity] = rank + 1; return [item.key, STRENGTH[Math.min(rank, STRENGTH.length - 1)]]; }));
  }, [trend.series]);
  const config: ChartConfig = useMemo(() => Object.fromEntries(trend.series.map((item) => [item.key, { label: t(ruleLabel(item.ruleId)), color: SEVERITY_COLOR[item.severity] }])), [trend.series]);
  const pick = (next: string) => { if (next) setRange(next as Range); };
  const visible = trend.series.filter((item) => on(item.ruleId, item.severity));

  return (
    <Card className="@container/card">
      <CardHeader>
        <CardTitle>{t("실행경고 추이")}</CardTitle>
        <CardAction>
          <ToggleGroup type="single" value={range} onValueChange={pick} variant="outline" className="hidden @[420px]/card:flex">
            {RANGES.map((item) => <ToggleGroupItem key={item.value} value={item.value} className="px-3">{t(item.label)}</ToggleGroupItem>)}
          </ToggleGroup>
          <Select value={range} onValueChange={pick}>
            <SelectTrigger className="flex w-24 @[420px]/card:hidden" size="sm" aria-label={t("기간")}><SelectValue /></SelectTrigger>
            <SelectContent>{RANGES.map((item) => <SelectItem key={item.value} value={item.value}>{t(item.label)}</SelectItem>)}</SelectContent>
          </Select>
        </CardAction>
      </CardHeader>
      <CardContent className="px-2 pt-2 sm:px-6">
        {shown.length === 0 ? (
          <div className="grid h-[176px] place-items-center text-sm text-muted-foreground">—</div>
        ) : (
          <>
            <ChartContainer config={config} className="aspect-auto h-[176px] w-full">
              <BarChart data={shown}>
                <CartesianGrid vertical={false} />
                <XAxis dataKey="date" tickLine={false} axisLine={false} tickMargin={8} minTickGap={24} tickFormatter={(value: string) => value.slice(5)} />
                <YAxis tickLine={false} axisLine={false} width={28} allowDecimals={false} />
                <Tooltip cursor={{ fill: "var(--accent)", opacity: 0.5 }} content={<DayTip series={visible} strength={strength} />} />
                {visible.map((item) => (
                  <Bar key={item.key} dataKey={item.key} stackId="alerts" fill={`var(--color-${item.key})`} fillOpacity={(lit == null || lit === item.ruleId ? 1 : 0.25) * strength[item.key]} maxBarSize={24} isAnimationActive={!settled} animationBegin={0} animationDuration={700} animationEasing="ease-out" />
                ))}
              </BarChart>
            </ChartContainer>
            <ul className="m-0 mt-3 flex list-none flex-wrap justify-end gap-x-4 gap-y-1 p-0 text-xs">
              {trend.series.map((item) => {
                const active = on(item.ruleId, item.severity);
                return (
                  <li key={item.key}>
                    <button type="button" aria-pressed={active} onClick={() => flip(item.ruleId)} onMouseEnter={() => setLit(item.ruleId)} onMouseLeave={() => setLit(null)} onFocus={() => setLit(item.ruleId)} onBlur={() => setLit(null)} className={cn("inline-flex items-center gap-1.5 rounded-md border-0 bg-transparent p-0 text-xs font-medium shadow-none hover:text-foreground", active ? "text-foreground" : "text-muted-foreground line-through")}>
                      <i className="size-2.5 rounded-sm" style={{ background: active ? SEVERITY_COLOR[item.severity] : "var(--border)", opacity: active ? strength[item.key] : 1 }} aria-hidden />{t(ruleLabel(item.ruleId))}<span className="tabular-nums text-muted-foreground">{item.count}</span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </>
        )}
      </CardContent>
    </Card>
  );
}
