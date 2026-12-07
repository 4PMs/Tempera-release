import { msg, t, useLang } from "@/i18n";
import { Fragment, useEffect, useMemo, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { MoreHorizontal } from "@/components/ui/icons";
import { Button, Dropdown, Menu, Message, Paginator, Search, Select, Table, WaitSpinner } from "@/components/ui/kit";
import type { Scenario } from "../scenario/types";
import type { PageRun } from "../run-history/types";
import { formatRelativeTime } from "../../utils/format";
import { isCustomScenario, useScenarioAuthoring } from "./useScenarioAuthoring";
import { useUrlParam } from "@/lib/useUrlParam";
import { SCENARIO_CATEGORIES, UNKNOWN_ENVIRONMENT } from "../../constants/scenarioCategories";
import { PAGE_BODY, SEARCH_WIDTH, Toolbar, listCount } from "../layout/PageHeader";
import { Blankslate } from "../ui/blankslate";
import { ControlLinkSheet } from "../controls/ControlLinkSheet";
import { ControlTags } from "../controls/ControlTags";
import { useControls } from "../controls/useControls";
import { useScenarioTaxonomy } from "./useScenarioTaxonomy";
import { SCENARIO_COPY } from "./scenarioCopy";
import { CONCLUSION_LABEL } from "./conclusion";
import { bandOf, cvssScore } from "../scenario-builder/cvss";
import { SeverityChip } from "../ui/severity";
import type { ScoreBand } from "../overview/findingsFeed";
import { builderText } from "../scenario-builder/catalogCopy";
import { cweName, owaspName } from "../scenario-builder/webTaxonomy";
import { api } from "../../api/client";
import { useEnvironment } from "../../app/environment";
import { useBenchmarkEnvironmentData } from "../overview/useBenchmarkEnvironmentData";

type Props = {
  scenarios: Scenario[];
  loading: boolean;
  error?: string | null;
  onRetry?: () => void;
  runs: PageRun[];
  /** Redirect the legacy create URL to the scenario builder on mount. */
  initialCreate?: boolean;
  onSaved: (scenario: Scenario) => void;
  onDeleted: (scenarioId: string) => void;
  onRun: (scenarioId: string) => void;
  onRunBenchmarkTask?: (task: string, targetIp: string | undefined, environment: string) => void;
  onOpenBenchmarkRun?: (runId: string) => void;
  onAnalyze: (scenarioId: string) => void;
  onCreate: () => void;
  /** Editing and copying happen in the builder: open a registered scenario there, or start a draft from it. */
  onOpenInBuilder: (scenarioId: string, clone: boolean) => void;
};

const PAGE_SIZE = 15;
const pct = (value: number | null) => (value == null ? "—" : `${Math.round(value * 100)}%`);
/** Taxonomy label without the parenthesised hint; legacy free-text categories are shown as they are. */
const categoryLabel = (id: string) => {
  const known = SCENARIO_CATEGORIES.find((item) => item.id === id.toLowerCase());
  return known ? t(known.label).split(" (")[0] : id;
};

const TIERS = [
  { id: "all", label: msg("전체") },
  { id: "builtin", label: msg("기본") },
  { id: "custom", label: msg("커스텀") },
] as const;

export function ScenarioLibraryPage({ scenarios, loading, error, onRetry, runs, initialCreate, onSaved, onDeleted, onRun, onRunBenchmarkTask, onOpenBenchmarkRun, onAnalyze, onCreate, onOpenInBuilder }: Props) {
  const { environment, environments, benchmarkKind, metadataReady } = useEnvironment();
  const benchmarkData = useBenchmarkEnvironmentData(benchmarkKind, environment);
  const catalogScenarios = useMemo(() => benchmarkKind
    ? (benchmarkData.tasks ?? []).map((task): Scenario => ({ id: task.task, title: task.task, category: task.task.split("/")[0], environment, tier: "builtin" }))
    : environment && environment !== "__all__" ? scenarios.filter((scenario) => scenario.environment === environment) : scenarios,
    [scenarios, environment, benchmarkKind, benchmarkData.tasks]);
  const viewRuns = benchmarkKind ? benchmarkData.runs : runs;
  const [query, setQueryRaw] = useUrlParam<string>("q", "");
  const [tier, setTierRaw] = useUrlParam<"all" | "builtin" | "custom">("tier", "all", ["all", "builtin", "custom"]);
  const [category, setCategoryRaw] = useUrlParam<string>("category", "all");
  const [sort, setSortRaw] = useUrlParam<"cvss" | "recent" | "name">("sort", "recent", ["cvss", "recent", "name"]);
  const [page, setPage] = useState(0);
  const resetting = <T,>(set: (value: T) => void) => (value: T) => {
    set(value);
    setPage(0);
  };
  const setQuery = resetting(setQueryRaw);
  const setTier = resetting(setTierRaw);
  const setCategory = resetting(setCategoryRaw);
  const setSort = resetting(setSortRaw);

  const authoring = useScenarioAuthoring({ scenarios, onSaved, onDeleted });
  useEffect(() => {
    if (initialCreate) onCreate();
    // Only on mount: the flag comes from the URL that brought us here.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const runsByScenario = useMemo(() => {
    const map = new Map<string, PageRun[]>();
    viewRuns.forEach((run) => { if (run.scenario) map.set(run.scenario, [...(map.get(run.scenario) ?? []), run]); });
    return map;
  }, [viewRuns]);

  const metrics = useMemo(() => {
    const map = new Map<string, { last: PageRun; lastStarted: number }>();
    runsByScenario.forEach((items, id) => {
      const last = items.reduce((best, run) => ((run.started_at ? Date.parse(run.started_at) : 0) > (best.started_at ? Date.parse(best.started_at) : 0) ? run : best));
      map.set(id, { last, lastStarted: last.started_at ? Date.parse(last.started_at) : 0 });
    });
    return map;
  }, [runsByScenario]);
  const taxonomy = useScenarioTaxonomy();
  /** The highest CVSS among the weaknesses a scenario goes after, where the catalogue has a vector for one. */
  const scoreOf = (id: string): number | null => (taxonomy[id]?.cwe ?? []).map((entry) => cvssScore(entry.cvss ?? undefined)).reduce<number | null>((best, value) => (value !== null && (best === null || value > best) ? value : best), null);

  const categories = useMemo(() => {
    const seen = new Map<string, string>();
    catalogScenarios.forEach((scenario) => scenario.category && seen.set(scenario.category, categoryLabel(scenario.category)));
    return [...seen].sort((a, b) => a[1].localeCompare(b[1]));
  }, [catalogScenarios]);

  /** The OWASP Top 10 category of the first weakness a scenario goes after: the library's own category field is empty for the built-in set. */
  const groupOf = (scenario: Scenario) => (taxonomy[scenario.id]?.cwe ?? []).map((entry) => entry.owasp?.id).find(Boolean) ?? "";
  // In the default order the list is grouped; a single group needs no heading, and a sort by time or score is one flat list.
  const grouped = sort === "name" && !benchmarkKind && new Set(catalogScenarios.map(groupOf)).size > 1;
  const rows = useMemo(() => {
    const q = query.trim().toLowerCase();
    const filtered = catalogScenarios.filter((scenario) => {
      const custom = isCustomScenario(scenario);
      if (tier === "custom" && !custom) return false;
      if (tier === "builtin" && custom) return false;
      if (category !== "all" && scenario.category !== category) return false;
      return !q || `${scenario.id} ${scenario.title || ""} ${scenario.summary || ""} ${scenario.description || ""}`.toLowerCase().includes(q);
    });
    const value = (scenario: Scenario) => {
      const item = metrics.get(scenario.id);
      if (sort === "cvss") return scoreOf(scenario.id) ?? -1;
      return item?.lastStarted ?? -1;
    };
    if (sort === "name") return grouped ? [...filtered].sort((a, b) => (groupOf(a) || "~").localeCompare(groupOf(b) || "~")) : filtered;
    return [...filtered].sort((a, b) => value(b) - value(a));
  }, [catalogScenarios, query, tier, category, sort, metrics, taxonomy, grouped]);
  const groupStats = useMemo(() => {
    const map = new Map<string, { count: number; max: number | null }>();
    rows.forEach((scenario) => {
      const key = groupOf(scenario);
      const score = scoreOf(scenario.id);
      const previous = map.get(key) ?? { count: 0, max: null };
      map.set(key, { count: previous.count + 1, max: score !== null && (previous.max === null || score > previous.max) ? score : previous.max });
    });
    return map;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rows, taxonomy]);

  const pageCount = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  const current = Math.min(page, pageCount - 1);
  const visible = rows.slice(current * PAGE_SIZE, (current + 1) * PAGE_SIZE);
  const filtering = query.trim() !== "" || tier !== "all" || category !== "all";

  const catalog = useControls();
  const lang = useLang();
  const [linking, setLinking] = useState<string>();
  const nowrap = { whiteSpace: "nowrap" as const };
  // A column no scenario fills is left out rather than shown as a column of dashes.
  const hasLinks = !benchmarkKind && catalog.available && catalogScenarios.some((scenario) => (catalog.links[scenario.id] ?? []).length > 0);
  if (environments === null || !metadataReady) return <main className="flex-1 overflow-y-auto"><div className={PAGE_BODY}><WaitSpinner size="large" /></div></main>;
  return (
    <main className="flex-1 overflow-y-auto" aria-label={t("시나리오")}>
      <div className={`${PAGE_BODY} gap-3`}>
        {authoring.actionError && (
          <Message type="error">
            {authoring.actionError} <Button appearance="subtle" label={t("닫기")} onClick={authoring.clearActionError} />
          </Message>
        )}

        <Toolbar
          filter={{ label: t("시나리오 구분"), value: tier, onChange: setTier, options: TIERS.map((item) => ({ value: item.id, label: t(item.label) })) }}
          count={listCount(rows.length, catalogScenarios.length)}
        >
          <Search inline value={query} onChange={(_event: unknown, change: { value: string }) => setQuery(change.value)} placeholder={t("ID, 제목, 설명 검색")} style={{ width: SEARCH_WIDTH, flex: "none" }} />
          <Select inline value={category} onChange={(_event: unknown, change: { value?: string | number | boolean }) => setCategory(String(change.value))} style={{ width: 200, flex: "none" }}>
            <Select.Option value="all" label={t("모든 카테고리")} />
            {categories.map(([id, label]) => <Select.Option key={id} value={id} label={label} />)}
          </Select>
          <Select inline value={sort} onChange={(_event: unknown, change: { value?: string | number | boolean }) => setSort(String(change.value) as typeof sort)} style={{ width: 180, flex: "none" }}>
            <Select.Option value="recent" label={t("최근 실행 순")} />
            {!benchmarkKind && <Select.Option value="cvss" label={t("CVSS 높은 순")} />}
            <Select.Option value="name" label={t("기본 순서")} />
          </Select>
          {filtering && <Button appearance="subtle" label={t("필터 초기화")} onClick={() => { setQuery(""); setTier("all"); setCategory("all"); }} />}
        </Toolbar>

        {(benchmarkKind ? benchmarkData.error : error) && <Message type="error">{t((benchmarkKind ? benchmarkData.error : error) ?? "")} {!benchmarkKind && onRetry && <Button appearance="subtle" label={t("다시 시도")} onClick={onRetry} disabled={loading} />}</Message>}
        {(benchmarkKind ? benchmarkData.tasks === null : loading && catalogScenarios.length === 0) ? <WaitSpinner size="large" />
          : !benchmarkKind && error && catalogScenarios.length === 0 ? null
          : rows.length === 0 ? <Blankslate title={benchmarkKind ? t("조건에 맞는 문제가 없습니다") : catalogScenarios.length ? t("조건에 맞는 시나리오가 없습니다") : t("시나리오가 없습니다")} description={!benchmarkKind && !catalogScenarios.length ? t("‘시나리오 조립’에서 추가해 주세요.") : undefined} />
          : (
            <Table headType="inline" className="[&_td]:py-1.5">
              <Table.Head>
                <Table.HeadCell>{t(benchmarkKind ? "문제" : "시나리오")}</Table.HeadCell>
                <Table.HeadCell style={{ width: 300 }}>{t(benchmarkKind ? "분류" : "취약점")}</Table.HeadCell>
                <Table.HeadCell align="right" style={{ width: benchmarkKind ? 72 : 120 }}>{benchmarkKind ? t("성공/채점") : "CVSS"}</Table.HeadCell>
                <Table.HeadCell style={{ width: 200 }}>{t("마지막 Run")}</Table.HeadCell>
                {hasLinks && <Table.HeadCell>{t("검증 항목")}</Table.HeadCell>}
                <Table.HeadCell>{" "}</Table.HeadCell>
              </Table.Head>
              <Table.Body>
                {visible.map((scenario, index) => {
                  const custom = isCustomScenario(scenario);
                  const item = metrics.get(scenario.id);
                  const info = taxonomy[scenario.id];
                  const weakness = info?.cwe?.[0];
                  const owasp = info?.cwe?.map((entry) => entry.owasp?.id).find(Boolean);
                  const score = scoreOf(scenario.id);
                  const taskRuns = runsByScenario.get(scenario.id) ?? [];
                  const taskScored = taskRuns.filter((run) => typeof run.goal_success === "boolean");
                  const taskSucceeded = taskScored.filter((run) => run.goal_success === true).length;
                  const conclusion = item?.last.assessment?.conclusion;
                  // Korean shows the authored title and description; a scenario without one says what weakness it goes after instead.
                  const copy = lang === "ko" ? SCENARIO_COPY[scenario.id] : undefined;
                  const title = copy?.title ?? builderText(scenario.title || scenario.summary || scenario.id);
                  const blurb = copy?.summary ?? (lang === "ko" && weakness ? t("{name} 취약점을 검증합니다", { name: cweName(weakness.id) }) : "");
                  const heading = grouped && (index === 0 || groupOf(visible[index - 1]) !== groupOf(scenario)) ? groupStats.get(groupOf(scenario)) : undefined;
                  return (
                    <Fragment key={scenario.id}>
                    {heading && (
                      <Table.Row>
                        <Table.Cell colSpan={hasLinks ? 6 : 5}>
                          <span className="flex items-baseline gap-2 py-0.5">
                            <b className="font-medium">{groupOf(scenario) ? `${groupOf(scenario).slice(0, 3)} ${owaspName(groupOf(scenario))}` : t("분류 없음")}</b>
                            <span className="tabular-nums text-muted-foreground">{t("{n}개", { n: heading.count })}</span>
                            {heading.max !== null && <SeverityChip band={bandOf(heading.max) as ScoreBand} value={heading.max} />}
                          </span>
                        </Table.Cell>
                      </Table.Row>
                    )}
                    <Table.Row data={scenario}
                      onPointerEnter={() => { if (!benchmarkKind) void api.getScenarioDefinition(scenario.id).catch(() => undefined); }}
                      onFocus={() => { if (!benchmarkKind) void api.getScenarioDefinition(scenario.id).catch(() => undefined); }}
                      onClick={() => benchmarkKind ? item && onOpenBenchmarkRun?.(item.last.run_id) : onAnalyze(scenario.id)}>
                      <Table.Cell>
                        <div className="min-w-0 max-w-[40rem]">
                          <span className="flex items-baseline gap-2">
                            <span className="truncate font-medium">{title}</span>
                            {custom && <Badge tone="brand">{t("커스텀")}</Badge>}
                            <code className="shrink-0 text-xs text-muted-foreground">{scenario.id}</code>
                          </span>
                          {blurb && <span className="block truncate text-muted-foreground" title={blurb}>{blurb}</span>}
                        </div>
                      </Table.Cell>
                      <Table.Cell>
                        {benchmarkKind ? <span className="text-muted-foreground">{scenario.category}</span> : weakness ? (
                          <div className="min-w-0 max-w-[18rem]" title={[cweName(weakness.id), owasp ? owaspName(owasp) : ""].filter(Boolean).join(" · ")}>
                            {cweName(weakness.id) !== weakness.id && <span className="block truncate">{cweName(weakness.id)}</span>}
                            <span className="block truncate font-mono text-xs text-muted-foreground">{weakness.id}{info!.cwe.length > 1 ? ` +${info!.cwe.length - 1}` : ""}{owasp ? ` · ${owasp.slice(0, 3)}` : ""}</span>
                          </div>
                        ) : <span className="text-muted-foreground/50">—</span>}
                      </Table.Cell>
                      <Table.Cell align="right" style={nowrap}>{benchmarkKind ? <span className="tabular-nums">{taskSucceeded}/{taskScored.length}</span> : score !== null ? <SeverityChip band={bandOf(score) as ScoreBand} value={score} /> : <span className="text-muted-foreground/50">—</span>}</Table.Cell>
                      <Table.Cell style={nowrap}>
                        {item ? <span>{benchmarkKind ? item.last.goal_success === true ? t("성공") : item.last.goal_success === false ? t("미성공") : t("미채점") : conclusion ? t(CONCLUSION_LABEL[conclusion]) : t("결과 없음")}<span className="text-muted-foreground"> · {item.lastStarted ? formatRelativeTime(new Date(item.lastStarted).toISOString()) : "—"}</span></span> : <span className="text-muted-foreground">{t("실행 전")}</span>}
                      </Table.Cell>
                      {hasLinks && <Table.Cell><ControlTags ids={catalog.links[scenario.id] ?? []} byId={catalog.byId} max={1} className="flex-nowrap" /></Table.Cell>}
                      <Table.Cell style={nowrap}>
                        <span onClick={(event) => event.stopPropagation()} className="inline-flex items-center gap-1">
                          <Button appearance="secondary" label={t("실행")} onClick={() => benchmarkKind ? onRunBenchmarkTask?.(scenario.id, benchmarkData.tasks?.find((task) => task.task === scenario.id)?.target_ip, environment ?? "") : onRun(scenario.id)} />
                          {!benchmarkKind && <Dropdown toggle={<Button appearance="subtle" aria-label={`${scenario.id} ${t("작업")}`} title={t("작업")}><MoreHorizontal className="size-4" aria-hidden /></Button>}>
                            <Menu>
                              <Menu.Item onClick={() => onOpenInBuilder(scenario.id, false)}>{t("조립에서 열기")}</Menu.Item>
                              <Menu.Item onClick={() => onOpenInBuilder(scenario.id, true)}>{t("복제해서 조립")}</Menu.Item>
                              {catalog.available && <Menu.Item onClick={() => setLinking(scenario.id)}>{t("검증 항목 연결")}</Menu.Item>}
                              {custom && <Menu.Divider />}
                              {custom && <Menu.Item onClick={() => void authoring.remove(scenario.id)}>{t("삭제")}</Menu.Item>}
                            </Menu>
                          </Dropdown>}
                        </span>
                      </Table.Cell>
                    </Table.Row>
                    </Fragment>
                  );
                })}
              </Table.Body>
            </Table>
          )}
        {pageCount > 1 && <Paginator current={current + 1} totalPages={pageCount} onChange={(_event: unknown, change: { page: number }) => setPage(change.page - 1)} />}
      </div>
      {authoring.dialogs}
      {linking && <ControlLinkSheet scenarioId={linking} catalog={catalog} onClose={() => setLinking(undefined)} />}
    </main>
  );
}
