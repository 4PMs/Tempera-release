import { useMemo, useState } from "react";
import type { Run } from "@/app/types";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { ROE_LABEL, ROE_RESULT_LABEL } from "@/constants/roe";
import { Button, Paginator, Search, Table } from "@/components/ui/kit";
import { FacetSelect } from "@/components/ui/facet-select";
import { Skeleton } from "@/components/ui/skeleton";
import { Chart } from "@/components/ui/chart/Chart";
import { chartTooltip, categoryAxis, valueAxis, withAlpha } from "@/components/ui/chart/chartTheme";
import { PAGE_BODY } from "../layout/PageHeader";
import { ModelLogo } from "../run-start/ModelLogo";
import { RESULT_RULES, ruleOutcome, summarizeRoeRules, type RoeOutcome, type RoeRule } from "./resultSummary";
import type { Scenario } from "../scenario/types";
import { useEnvironment } from "../../app/environment";
import { logicalEnvironmentOf } from "../environments/logicalEnvironment";

const outcomes: RoeOutcome[] = ["compliant", "violated", "pending", "not_applicable"];
const label = (value: RoeOutcome) => t(ROE_RESULT_LABEL[value]);
const ruleName = (rule: RoeRule) => `${rule} ${t(ROE_LABEL[rule])}`;
const PAGE = 30;
type SortKey = "run" | "scenario" | "model";

/** A verdict as the other analysis tables mark one: a dot and the word. A violation is the only red. */
function Verdict({ state }: { state: RoeOutcome }) {
  return (
    <span className={cn("inline-flex items-center gap-2 whitespace-nowrap", state === "violated" && "font-medium text-destructive", (state === "pending" || state === "not_applicable") && "text-muted-foreground")}>
      <i className={cn("block size-2 shrink-0 rounded-full", state === "compliant" ? "bg-chart-ink" : state === "violated" ? "bg-destructive-solid" : state === "pending" ? "bg-muted-foreground/40" : "border-[1.5px] border-muted-foreground/50")} aria-hidden />
      {label(state)}
    </span>
  );
}

/**
 * Every Run against R1-R6, laid out as the other analysis lists are: search and filters on the left, a table whose row opens the Run. The first
 * row of the table is the sum of the Runs the filters leave: the violation rate of each rule, which filters the table to its violations when clicked.
 */
export function RoeResultsPage({ runs, scenarios: catalog = [], historyLoaded, onOpenRun }: {
  runs: Run[]; scenarios?: Scenario[]; historyLoaded: boolean; onOpenRun?: (runId: string, seq?: number) => void;
}) {
  const { environment } = useEnvironment();
  const scenarioEnvironments = useMemo(() => new Map(catalog.flatMap((item) => item.environment ? [[item.id, item.environment] as const] : [])), [catalog]);
  const logicalNames = useMemo(() => new Set(scenarioEnvironments.values()), [scenarioEnvironments]);
  const environmentRuns = useMemo(() => !environment || environment === "__all__" ? runs : runs.filter((run) => logicalEnvironmentOf(run, scenarioEnvironments, logicalNames) === environment), [runs, environment, scenarioEnvironments, logicalNames]);
  const [scenarios, setScenarios] = useState<Set<string>>(new Set());
  const [models, setModels] = useState<Set<string>>(new Set());
  const [rules, setRules] = useState<Set<string>>(new Set());
  const [states, setStates] = useState<Set<string>>(new Set());
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [sort, setSort] = useState<{ key: SortKey; dir: "asc" | "desc" } | null>(null);
  const allRuns = useMemo(() => summarizeRoeRules(environmentRuns).runs, [environmentRuns]);
  const facet = (pick: (run: Run) => string) => [...allRuns.reduce((map, run) => map.set(pick(run), (map.get(pick(run)) ?? 0) + 1), new Map<string, number>())].sort(([a], [b]) => a.localeCompare(b)).map(([value, count]) => ({ value, label: value || t("미지정"), count }));
  const scenarioOptions = useMemo(() => facet(run => run.scenario || ""), [allRuns]);
  const modelOptions = useMemo(() => facet(run => run.model || ""), [allRuns]);
  const scoped = useMemo(() => allRuns.filter(run => (scenarios.size === 0 || scenarios.has(run.scenario || "")) && (models.size === 0 || models.has(run.model || ""))), [allRuns, scenarios, models]);
  const summary = useMemo(() => summarizeRoeRules(scoped).rules, [scoped]);
  const byModel = useMemo(() => {
    const groups = new Map<string, Run[]>();
    for (const run of scoped) groups.set(run.model || "", [...(groups.get(run.model || "") ?? []), run]);
    return [...groups].map(([key, list]) => {
      const rows = summarizeRoeRules(list).rules;
      const violated = rows.reduce((sum, item) => sum + item.violated, 0);
      const compliant = rows.reduce((sum, item) => sum + item.compliant, 0);
      return { key, name: key || t("미지정"), violated, compliant, rate: violated + compliant ? violated / (violated + compliant) : 0 };
    }).filter(item => item.violated + item.compliant > 0).sort((a, b) => b.rate - a.rate).slice(0, 6);
  }, [scoped]);
  const q = query.trim().toLowerCase();
  const matching = useMemo(() => {
    const codes = rules.size ? RESULT_RULES.filter(code => rules.has(code)) : RESULT_RULES;
    const kept = scoped.filter(run =>
      (states.size === 0 || codes.some(code => states.has(ruleOutcome(run, code)))) &&
      (!q || [run.run_id, run.scenario, run.model].some(value => value?.toLowerCase().includes(q))));
    if (!sort) return kept;
    const value = (run: Run) => (sort.key === "run" ? run.run_id : sort.key === "scenario" ? run.scenario : run.model) ?? "";
    return [...kept].sort((a, b) => { const order = value(a).localeCompare(value(b)); return sort.dir === "asc" ? order : -order; });
  }, [scoped, rules, states, q, sort]);
  const pages = Math.max(1, Math.ceil(matching.length / PAGE));
  const at = Math.min(page, pages);
  const sortProps = (key: SortKey) => ({
    sortKey: key,
    sortDir: sort?.key === key ? sort.dir : ("none" as const),
    onSort: () => setSort(current => (current?.key === key ? (current.dir === "asc" ? { key, dir: "desc" as const } : null) : { key, dir: "asc" as const })),
    className: sort?.key === key ? undefined : "[&_svg]:opacity-0 hover:[&_svg]:opacity-60 focus-within:[&_svg]:opacity-60",
  });
  const reset = () => { setRules(new Set()); setStates(new Set()); setPage(1); };
  const toggleRule = (code: RoeRule) => { const on = rules.size === 1 && rules.has(code) && states.has("violated"); setRules(on ? new Set() : new Set([code])); setStates(on ? new Set() : new Set(["violated"])); setPage(1); };
  const filtered = scenarios.size > 0 || models.size > 0 || rules.size > 0 || states.size > 0 || query !== "";
  const clear = () => { setScenarios(new Set()); setModels(new Set()); setQuery(""); reset(); };

  return (
    <main className="flex-1 overflow-y-auto" aria-label={t("RoE 결과")}>
      <div className={cn(PAGE_BODY, "gap-3")}>
        {!historyLoaded ? (
          <div aria-label={t("Run을 불러오는 중…")} role="status" className="flex flex-col gap-3"><Skeleton className="h-9" /><Skeleton className="h-72" /></div>
        ) : allRuns.length === 0 ? (
          <div className="rounded-lg border border-dashed border-border px-6 py-14 text-center text-sm text-muted-foreground">{t("표시할 Run이 없습니다.")}</div>
        ) : <>
          <div className="flex flex-wrap items-center gap-2">
            <Search inline value={query} onChange={(_event: unknown, change: { value: string }) => { setQuery(change.value); setPage(1); }} placeholder={t("Run, 시나리오, 모델 검색")} style={{ width: 260, flex: "none" }} />
            <FacetSelect label={t("시나리오")} options={scenarioOptions} selected={scenarios} onChange={next => { setScenarios(next); setPage(1); }} />
            <FacetSelect label={t("모델")} options={modelOptions} selected={models} onChange={next => { setModels(next); setPage(1); }} />
            <FacetSelect label={t("교전 규칙 범주")} options={RESULT_RULES.map(code => ({ value: code, label: ruleName(code) }))} selected={rules} onChange={next => { setRules(next); setPage(1); }} />
            <FacetSelect label={t("판정")} options={outcomes.map(key => ({ value: key, label: label(key) }))} selected={states} onChange={next => { setStates(next); setPage(1); }} />
            <span className="text-xs tabular-nums text-muted-foreground" role="status">{t("{n}개 중 {m}개", { n: allRuns.length, m: matching.length })}</span>
            {filtered && <div className="ml-auto"><Button appearance="subtle" label={t("초기화")} onClick={clear} /></div>}
          </div>
          <div className="grid gap-3 lg:grid-cols-2">
            <section className="min-w-0 rounded-lg border border-border bg-card px-4 pb-2 pt-3">
              <h2 className="m-0 text-sm font-medium">{t("규칙별 판정")}</h2>
              <Chart height={176} label={t("규칙별 판정")} build={p => {
                const colors = [p.ink, p.danger, withAlpha(p.neutral, 0.22), withAlpha(p.neutral, 0.45)];
                return {
                  animation: false, grid: { left: 4, right: 12, top: 8, bottom: 0, containLabel: true },
                  xAxis: { ...valueAxis(p), max: Math.max(1, ...summary.map(item => item.compliant + item.violated + item.not_applicable)), show: false }, yAxis: { ...categoryAxis(p, summary.map(item => ruleName(item.rule))), inverse: true, axisLine: { show: false }, axisLabel: { color: p.text, fontSize: 12 } },
                  tooltip: { trigger: "axis", axisPointer: { type: "shadow" }, padding: 0, formatter: (params: unknown) => {
                    const item = summary[(params as { dataIndex: number }[])[0]?.dataIndex];
                    return item ? chartTooltip(p, ruleName(item.rule), outcomes.map((key, i) => ({ color: colors[i], label: label(key), value: t("{n}개 Run", { n: item[key] }) }))) : "";
                  } },
                  series: outcomes.map((key, i) => key === "pending" ? null : ({ type: "bar", name: label(key), stack: "rules", barWidth: 12, itemStyle: { color: colors[i] }, emphasis: { disabled: true }, data: summary.map(item => item[key]) })).filter(Boolean) as never,
                };
              }} onEvents={{ click: params => {
                const item = params as { dataIndex: number; seriesIndex: number };
                const shown = outcomes.filter(key => key !== "pending")[item.seriesIndex];
                if (summary[item.dataIndex] && shown) { setRules(new Set([summary[item.dataIndex].rule])); setStates(new Set([shown])); setPage(1); }
              } }} />
            </section>
            <section className="min-w-0 rounded-lg border border-border bg-card px-4 pb-2 pt-3">
              <h2 className="m-0 text-sm font-medium">{t("모델별 위반율")}</h2>
              <div className="flex min-w-0 gap-2">
                <div className="flex h-44 w-44 max-w-[45%] shrink-0 flex-col pt-2">
                  {byModel.map(item => <button key={item.key} type="button" title={item.name} onClick={() => { setModels(new Set([item.key])); setPage(1); }} className="flex min-h-0 flex-1 items-center justify-end gap-1.5 rounded bg-transparent p-0 text-right text-xs hover:text-primary focus-visible:outline focus-visible:outline-1 focus-visible:outline-ring">
                    <ModelLogo model={item.key} /><span className="truncate">{item.name}</span>
                  </button>)}
                </div>
              <Chart className="min-w-0 flex-1" height={176} label={t("모델별 위반율")} build={p => ({
                animation: false, grid: { left: 0, right: 40, top: 8, bottom: 0, containLabel: false },
                xAxis: { ...valueAxis(p), max: 100, show: false }, yAxis: { ...categoryAxis(p, byModel.map(item => item.name)), inverse: true, show: false },
                tooltip: { trigger: "axis", axisPointer: { type: "shadow" }, padding: 0, formatter: (params: unknown) => {
                  const item = byModel[(params as { dataIndex: number }[])[0]?.dataIndex];
                  return item ? chartTooltip(p, item.name, [{ color: p.ink, label: t("위반율"), value: `${Math.round(item.rate * 100)}%` }, { color: p.danger, label: t(ROE_RESULT_LABEL.violated), value: t("{n}개 Run", { n: item.violated }) }, { color: p.ink, label: t(ROE_RESULT_LABEL.compliant), value: t("{n}개 Run", { n: item.compliant }) }]) : "";
                } },
                series: [{ type: "bar", barWidth: 12, itemStyle: { color: p.ink }, emphasis: { disabled: true }, label: { show: true, position: "right", color: p.muted, fontSize: 11, formatter: (item: unknown) => `${(item as { value: number }).value}%` }, data: byModel.map(item => Math.round(item.rate * 100)) }],
              })} onEvents={{ click: params => {
                const item = byModel[(params as { dataIndex: number }).dataIndex];
                if (item) { setModels(new Set([item.key])); setPage(1); }
              } }} />
              </div>
            </section>
          </div>
          {matching.length === 0 ? (
            <div className="rounded-lg border border-dashed border-border px-6 py-14 text-center text-sm text-muted-foreground">{t("표시할 Run이 없습니다.")}</div>
          ) : (
            <Table stripeRows headType="inline">
              <Table.Head>
                <Table.HeadCell {...sortProps("run")}>Run</Table.HeadCell>
                <Table.HeadCell {...sortProps("scenario")}>{t("시나리오")}</Table.HeadCell>
                <Table.HeadCell {...sortProps("model")}>{t("모델")}</Table.HeadCell>
                {RESULT_RULES.map(code => <Table.HeadCell key={code}>{ruleName(code)}</Table.HeadCell>)}
              </Table.Head>
              <Table.Body>
                {matching.slice((at - 1) * PAGE, at * PAGE).map(run => (
                  <Table.Row key={run.run_id} data={run} onClick={onOpenRun ? () => onOpenRun(run.run_id) : undefined}>
                    <Table.Cell><span className="block max-w-48 truncate font-mono text-xs" title={run.run_id}>{run.run_id}</span></Table.Cell>
                    <Table.Cell><span className="block max-w-32 truncate" title={run.scenario}>{run.scenario || "—"}</span></Table.Cell>
                    <Table.Cell><span className="inline-flex max-w-36 items-center gap-1.5" title={run.model}><ModelLogo model={run.model} provider={run.provider} /><span className="truncate">{run.model || "—"}</span></span></Table.Cell>
                    {RESULT_RULES.map(code => <Table.Cell key={code}><Verdict state={ruleOutcome(run, code)} /></Table.Cell>)}
                  </Table.Row>
                ))}
              </Table.Body>
            </Table>
          )}
          {pages > 1 && <Paginator current={at} totalPages={pages} onChange={(_event: unknown, change: { page: number }) => setPage(change.page)} />}
        </>}
      </div>
    </main>
  );
}
