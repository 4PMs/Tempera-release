import { useCallback, useEffect, useMemo, useState } from "react";
import { t, useLang } from "@/i18n";
import { Time } from "@/components/ui/time";
import { Message, Paginator, Search, Select, Table, WaitSpinner } from "@/components/ui/kit";
import { api } from "../../api/client";
import { BAND_LABEL } from "../overview/findingsFeed";
import type { ScoreBand } from "../overview/findingsFeed";
import { duration } from "../analysis/analysisModel";
import { PAGE_BODY, SEARCH_WIDTH, Toolbar, listCount } from "../layout/PageHeader";
import { Blankslate } from "../ui/blankslate";
import type { PageRun } from "../run-history/types";
import { QUEUES, queueCounts, queueTrends, queuesOf, type Queue, type RunScore } from "./listModel";
import { STATUS_LABEL } from "./overviewModel";
import { cn } from "@/lib/utils";
import { roeRuleText } from "../alerts/alertFeed";
import { runTail } from "../../utils/format";
import { ResultChip } from "../ui/result-chip";
import { benchmarkResult, type BenchmarkKind } from "../benchmark-workers/benchmarkResult";
import { benchmarkPageRun, benchmarkRunReference } from "./benchmarkRuns";
import { filterRunsByRange, useTimeRange } from "../../lib/timeRange";
import { isTerminalStatus } from "../run-history/types";
import { useEnvironment } from "../../app/environment";

const PAGE_SIZE = 50;
type SortKey = "scenario" | "model" | "started" | "status" | "goal" | "cvss" | "findings" | "roe" | "steps" | "tokens" | "duration";

type SortState = { key: SortKey; dir: "asc" | "desc" };

type Props = {
  runs: PageRun[];
  historyLoaded: boolean;
  titleOf: (run: PageRun) => string;
  onOpen: (runId: string) => void;
};

const QUEUE_LABEL: Record<Queue, string> = { attention: "우선 검토", reached: "목표 도달", roe: "교전 규칙 위반", unreliable: "결과 확정 불가", unmeasured: "측정 안 됨" };
/** The RoE rules a Run broke (`R3`), from the counts the Run recorded; empty when it recorded none. */
const brokenRules = (run: PageRun): string[] => Object.entries(run.roe_categories ?? {}).filter(([code, item]) => /^R[1-6]$/.test(code) && (item.violation_count ?? 0) > 0).map(([code]) => code).sort();

/** What a Run came to: whether it reached its goal and whether it broke the rules of engagement, each with the shape it has in the timeline. */
function RunResult({ run }: { run: PageRun }) {
  const broken = (run.violation_count ?? 0) > 0 || run.roe_compliant === false;
  const rules = brokenRules(run);
  return (
    <span className="flex items-center gap-1.5 whitespace-nowrap">
      {run.goal_success == null ? <span className="text-muted-foreground" title={t("측정 안 됨")}>—</span> : <ResultChip kind={run.goal_success ? "goal" : "miss"}>{run.goal_success ? t("도달") : t("미도달")}</ResultChip>}
      {broken && <ResultChip kind="violation">{rules.length > 0 ? roeRuleText(rules, t) : t("위반 {n}건", { n: Math.max(run.violation_count ?? 0, 1) })}</ResultChip>}
    </span>
  );
}

/**
 * The finished Runs together, for a customer who has just run the red team and asks which Runs to read first: five queues of Runs (a
 * queue is also the filter on the table), how repeatable each scenario's attack is, and how severe against how fast each Run that reached
 * its goal was. A row opens that Run's analysis. What the Runs say over time is the home dashboard.
 */
export function RunListPage({ runs, historyLoaded, titleOf, onOpen }: Props) {
  const lang = useLang();
  const { environment } = useEnvironment();
  const timeRange = useTimeRange();
  const [benchmarkRuns, setBenchmarkRuns] = useState<PageRun[]>([]);
  const [benchmarkLoaded, setBenchmarkLoaded] = useState(false);
  const [benchmarkError, setBenchmarkError] = useState("");
  const [environmentFilter, setEnvironmentFilter] = useState("");
  const [logicalEnvironmentByTarget, setLogicalEnvironmentByTarget] = useState<Record<string, string>>({});
  const [benchmarkEnvironmentByKind, setBenchmarkEnvironmentByKind] = useState<Partial<Record<BenchmarkKind, string>>>({});
  useEffect(() => {
    let active = true;
    api.getEnvironments().then((items: Array<{ name: string; logical_environment?: string; adapter?: string; benchmark_kind?: BenchmarkKind }>) => {
      if (active) {
        setLogicalEnvironmentByTarget(Object.fromEntries(items.filter((item) => item.logical_environment).map((item) => [item.name, item.logical_environment!] as const)));
        setBenchmarkEnvironmentByKind(Object.fromEntries(items.filter((item) => item.adapter === "benchmark-worker" && item.benchmark_kind).map((item) => [item.benchmark_kind!, item.logical_environment || item.name])));
      }
    }).catch(() => undefined);
    return () => { active = false; };
  }, []);
  useEffect(() => { setEnvironmentFilter(environment && environment !== "__all__" ? environment : ""); }, [environment]);
  const [scores, setScores] = useState<Record<string, RunScore>>({});
  const [queue, setQueue] = useState<Queue | null>(null);
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(0);
  const [sort, setSort] = useState<SortState>({ key: "started", dir: "desc" });
  useEffect(() => {
    let active = true;
    const refresh = async () => {
      try {
        const workers = await api.getBenchmarkWorkers();
        const kinds: BenchmarkKind[] = workers.workers.filter((worker) => worker.configured).map((worker) => worker.kind);
        const results = await Promise.allSettled(kinds.map((kind) => api.listBenchmarkRuns(kind)));
        if (!active) return;
        setBenchmarkRuns(results.flatMap((result, index) => result.status === "fulfilled"
          ? result.value.runs.map((job) => benchmarkPageRun(kinds[index], job, benchmarkEnvironmentByKind[kinds[index]] ?? kinds[index])) : []));
        setBenchmarkError(results.some((result) => result.status === "rejected") ? "일부 벤치마크 Run을 불러오지 못했습니다." : "");
      } catch {
        if (active) setBenchmarkError("벤치마크 worker 상태를 확인하지 못했습니다.");
      } finally {
        if (active) setBenchmarkLoaded(true);
      }
    };
    void refresh();
    const timer = window.setInterval(() => { void refresh(); }, 15000);
    return () => { active = false; window.clearInterval(timer); };
  }, [benchmarkEnvironmentByKind]);
  const allRuns = useMemo(() => {
    const byId = new Map(runs.map((run) => [run.run_id, run]));
    for (const run of filterRunsByRange(benchmarkRuns, timeRange, (item) => !isTerminalStatus(item.status))) byId.set(run.run_id, run);
    return [...byId.values()];
  }, [runs, benchmarkRuns, timeRange]);
  const environmentOf = (run: PageRun) => logicalEnvironmentByTarget[run.environment ?? ""] ?? run.environment ?? "";
  const environments = useMemo(() => [...new Set(allRuns.map(environmentOf).filter(Boolean))].sort(), [allRuns, logicalEnvironmentByTarget]);
  useEffect(() => { api.getRunScores().then(setScores).catch(() => undefined); }, [runs.length]);
  const sorted = useMemo(() => {
    const value = (run: PageRun): string | number => {
      const score = scores[run.run_id];
      if (sort.key === "scenario") return titleOf(run).toLocaleLowerCase();
      if (sort.key === "model") return (run.model ?? "").toLocaleLowerCase();
      if (sort.key === "started") return run.started_at ? Date.parse(run.started_at) : 0;
      if (sort.key === "status") return run.status;
      if (sort.key === "goal") return run.goal_success == null ? -1 : run.goal_success ? 1 : 0;
      if (sort.key === "cvss") return score?.score ?? -1;
      if (sort.key === "findings") return score?.proven ?? -1;
      if (sort.key === "roe") return run.violation_count ?? (run.roe_compliant === false ? 1 : 0);
      if (sort.key === "steps") return run.steps ?? -1;
      if (sort.key === "tokens") return run.tokens_total ?? -1;
      return run.duration_sec ?? -1;
    };
    return [...allRuns].sort((a, b) => {
      const left = value(a);
      const right = value(b);
      const result = left < right ? -1 : left > right ? 1 : a.run_id.localeCompare(b.run_id);
      return sort.dir === "asc" ? result : -result;
    });
  }, [allRuns, scores, sort, titleOf]);
  const scoped = useMemo(() => environmentFilter ? sorted.filter((run) => environmentOf(run) === environmentFilter) : sorted, [sorted, environmentFilter, logicalEnvironmentByTarget]);
  const counts = useMemo(() => queueCounts(scoped, scores), [scoped, scores]);
  const trends = useMemo(() => queueTrends(scoped, scores), [scoped, scores]);
  const rows = useMemo(() => {
    const needle = query.trim().toLowerCase();
    const inQueue = queue ? scoped.filter((run) => queuesOf(run, scores[run.run_id]).includes(queue)) : scoped;
    return needle ? inQueue.filter((run) => `${titleOf(run)} ${run.run_id} ${environmentOf(run)} ${run.model ?? ""} ${run.status}`.toLowerCase().includes(needle)) : inQueue;
  }, [scoped, scores, queue, query, titleOf, logicalEnvironmentByTarget]);
  // A new filter or search starts at the first page; a shorter list never leaves you on a page past its end.
  useEffect(() => { setPage(0); }, [queue, query, sort, environmentFilter]);
  const pages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  const at = Math.min(page, pages - 1);
  const shown = useMemo(() => rows.slice(at * PAGE_SIZE, (at + 1) * PAGE_SIZE), [rows, at]);
  // A column no Run fills is left out rather than drawn as a column of dashes.
  // The environment column repeats the filter above it when one is chosen; cost columns that are empty for every Run are left out too.
  const hasSteps = rows.some((run) => (run.steps ?? 0) > 0);
  const hasTokens = rows.some((run) => (run.tokens_total ?? 0) > 0);
  const wide = "hidden xl:table-cell";
  const hasScore = rows.some((run) => scores[run.run_id]?.score != null || (scores[run.run_id]?.mapped ?? 0) > 0);
  const toggleSort = (key: SortKey) => setSort((current) => current.key === key ? { key, dir: current.dir === "desc" ? "asc" : "desc" } : { key, dir: key === "started" ? "desc" : "asc" });

  const tokens = (n: number | null | undefined) => (n == null ? "—" : n >= 1_000_000 ? `${(n / 1_000_000).toFixed(2)}M` : n >= 1_000 ? `${(n / 1_000).toFixed(1)}K` : String(n));
  const sortProps = (key: SortKey) => ({
    sortKey: key,
    sortDir: sort.key === key ? sort.dir : ("none" as const),
    onSort: () => toggleSort(key),
    // The arrow of a column that is not the one sorted stays out of sight until the header is pointed at.
    className: sort.key === key ? undefined : "[&_svg]:opacity-0 hover:[&_svg]:opacity-60 focus-within:[&_svg]:opacity-60",
  });

  if (sorted.length === 0 && !(historyLoaded && benchmarkLoaded)) return <main className="flex-1 overflow-y-auto" aria-label={t("Run 분석")}><div className={PAGE_BODY}>{benchmarkError && <Message type="error">{benchmarkError}</Message>}<WaitSpinner size="large" /></div></main>;
  return (
    <main className="flex-1 overflow-y-auto" aria-label={t("Run 분석")}>
      <div className={`${PAGE_BODY} gap-3`}>
        {benchmarkError && <Message type="error">{benchmarkError}</Message>}
        <Toolbar
          filter={{ label: t("Run 분류"), value: (queue ?? "all") as "all" | Queue, onChange: (value) => setQueue(value === "all" ? null : value), options: [{ value: "all", label: t("전체"), count: scoped.length }, ...QUEUES.map((id) => ({ value: id, label: t(QUEUE_LABEL[id]), count: counts[id] }))] }}
          count={rows.length > PAGE_SIZE ? `${listCount(rows.length, scoped.length)} · ${at * PAGE_SIZE + 1}–${at * PAGE_SIZE + shown.length}` : listCount(rows.length, scoped.length)}
        >
          <Search inline value={query} onChange={(_event: unknown, data: { value: string }) => setQuery(data.value)} placeholder={t("시나리오, Run ID, 모델 검색")} style={{ width: SEARCH_WIDTH, flex: "none" }} />
          <Select inline value={environmentFilter} aria-label={t("환경")} onChange={(_event: unknown, change: { value?: string | number | boolean }) => setEnvironmentFilter(String(change.value ?? ""))} style={{ width: 170, flex: "none" }}>
            <Select.Option value="" label={t("모든 환경")} />
            {environments.map((name) => <Select.Option key={name} value={name} label={name} />)}
          </Select>
          {QUEUES.reduce((sum, id) => sum + counts[id], 0) > scoped.length && <span className="text-xs text-muted-foreground">{t("한 Run은 여러 큐에 속할 수 있습니다")}</span>}
        </Toolbar>
        {rows.length > 0 && (
          <Table stripeRows headType="inline" className="[&_td]:px-2 [&_td]:py-1.5 [&_th]:px-2">
            <Table.Head>
              <Table.HeadCell {...sortProps("goal")}>{t("결과")}</Table.HeadCell>
              <Table.HeadCell {...sortProps("scenario")}>{t("시나리오")}</Table.HeadCell>
              {!environmentFilter && <Table.HeadCell>{t("환경")}</Table.HeadCell>}
              <Table.HeadCell {...sortProps("model")} className={cn(sortProps("model").className, wide)}>{t("모델")}</Table.HeadCell>
              <Table.HeadCell {...sortProps("started")}>{t("시작")}</Table.HeadCell>
              <Table.HeadCell {...sortProps("status")}>{t("종료 상태")}</Table.HeadCell>
              {hasScore && <Table.HeadCell {...sortProps("cvss")} align="right">{t("CVSS")}</Table.HeadCell>}
              {hasScore && <Table.HeadCell {...sortProps("findings")} align="right">{t("취약점 항목")}</Table.HeadCell>}
              {hasSteps && <Table.HeadCell {...sortProps("steps")} align="right" className={cn(sortProps("steps").className, wide)}>{t("액션")}</Table.HeadCell>}
              {hasTokens && <Table.HeadCell {...sortProps("tokens")} align="right" className={cn(sortProps("tokens").className, wide)}>{t("토큰")}</Table.HeadCell>}
              <Table.HeadCell {...sortProps("duration")} align="right">{t("소요")}</Table.HeadCell>
            </Table.Head>
            <Table.Body>
              {shown.map((run) => {
                const score = scores[run.run_id];
                return (
                  <Table.Row key={run.run_id} data={run} onClick={() => onOpen(run.run_id)}>
                    <Table.Cell><RunResult run={run} /></Table.Cell>
                    <Table.Cell>
                      <div className="min-w-0">
                        <span className="block whitespace-nowrap">{titleOf(run)}</span>
                        <span className="block whitespace-nowrap font-mono text-xs text-muted-foreground" title={run.run_id}>{runTail(run.run_id, 28)}</span>
                      </div>
                    </Table.Cell>
                    {!environmentFilter && <Table.Cell className="whitespace-nowrap text-muted-foreground">{environmentOf(run) || "—"}</Table.Cell>}
                    <Table.Cell className={cn("max-w-[120px] truncate text-muted-foreground", wide)} title={run.model ?? undefined}>{run.model ?? "—"}</Table.Cell>
                    <Table.Cell className="whitespace-nowrap text-muted-foreground"><Time value={run.started_at} seconds={false} /></Table.Cell>
                    <Table.Cell className={cn("whitespace-nowrap", run.status === "failed" ? "font-medium" : "text-muted-foreground")}>{benchmarkRunReference(run.run_id) ? benchmarkResult(benchmarkRunReference(run.run_id)!.kind, { job_id: run.run_id, status: run.status, score: run.benchmark_score }).label : t(STATUS_LABEL[run.status] ?? run.status)}</Table.Cell>
                    {hasScore && <Table.Cell align="right" className="whitespace-nowrap tabular-nums">{score?.score != null ? score.score.toFixed(1) : "—"}</Table.Cell>}
                    {hasScore && <Table.Cell align="right" className="whitespace-nowrap tabular-nums">{score && score.mapped > 0 ? `${score.proven} / ${score.mapped}` : "—"}</Table.Cell>}
                    {hasSteps && <Table.Cell align="right" className={cn("whitespace-nowrap tabular-nums text-muted-foreground", wide)}>{run.steps ?? "—"}</Table.Cell>}
                    {hasTokens && <Table.Cell align="right" className={cn("whitespace-nowrap tabular-nums text-muted-foreground", wide)}>{tokens(run.tokens_total)}</Table.Cell>}
                    <Table.Cell align="right" className="whitespace-nowrap tabular-nums text-muted-foreground">{duration(run.duration_sec != null ? run.duration_sec * 1000 : null)}</Table.Cell>
                  </Table.Row>
                );
              })}
            </Table.Body>
          </Table>
        )}
        {rows.length === 0 && <Blankslate title={sorted.length === 0 ? t("끝난 Run이 없습니다") : t("조건에 맞는 Run이 없습니다")} />}
        {pages > 1 && <Paginator current={at + 1} totalPages={pages} onChange={(_event: unknown, data: { page: number }) => setPage(data.page - 1)} />}
      </div>
    </main>
  );
}
