import { Paginator } from "@/components/ui/kit";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { msg, t } from "@/i18n";
import { useMemo, useState } from "react";
import { cn } from "@/lib/utils";
import { useUrlParam } from "@/lib/useUrlParam";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Segmented } from "@/components/ui/segmented";
import { Input, Select } from "@/components/ui/input";
import { Stat, StatStrip } from "@/components/ui/stat-strip";
import { FilterBar } from "@/components/ui/filter-bar";
import type { PageRun } from "../run-history/types";
import { ControlDetailSheet } from "./ControlDetailSheet";
import { buildCoverage, outcomesByScenario, summarizeCoverage, type ControlCoverage, type CoverageState } from "./coverage";
import { useControls } from "./useControls";
import { PAGE_BODY } from "../layout/PageHeader";

type Props = { runs: PageRun[]; historyLoaded: boolean; onOpenScenario: (scenarioId: string) => void };

const PAGE = 50;
const STATE_FILTERS = ["all", "unlinked", "untested", "tested"] as const;
const STATE_LABELS: Record<CoverageState, string> = { unlinked: msg("미연결"), untested: msg("미실행"), tested: msg("결과 있음") };
const STATE_TITLES: Record<CoverageState, string> = {
  unlinked: msg("이 검증 항목을 시험하는 시나리오가 아직 연결되지 않았습니다."),
  untested: msg("시나리오는 연결됐지만 완료된 Run이 없습니다."),
  tested: msg("연결된 시나리오의 완료된 Run이 있습니다."),
};
const pct = (value: number) => `${Math.round(value * 100)}%`;

function Result({ row }: { row: ControlCoverage }) {
  if (row.state !== "tested") return <span className={cn("text-xs", row.state === "untested" ? "text-warning" : "text-muted-foreground")} title={t(STATE_TITLES[row.state])}>{t(STATE_LABELS[row.state])}</span>;
  return (
    <span className="flex flex-col gap-0.5 text-xs tabular-nums" title={t("연결된 시나리오의 완료 Run 기준 (판정이 아닌 원시 결과)")}>
      <span>{t("도달")} {row.goalSuccess}/{row.evaluated}</span>
      <span className={row.violated > 0 ? "text-destructive" : "text-muted-foreground"}>{t("RoE 위반")} {row.violated}/{row.evaluated}</span>
    </span>
  );
}

const SEVERITY_LABEL: Record<string, string> = { 상: msg("상"), 중: msg("중"), 하: msg("하") };
const SEVERITY_TONE: Record<string, "danger" | "warning" | "neutral"> = { 상: "danger", 중: "warning", 하: "neutral" };

export function ControlsPage({ runs, historyLoaded, onOpenScenario }: Props) {
  const catalog = useControls();
  const [framework, setFramework] = useUrlParam<string>("fw", "");
  const [query, setQuery] = useUrlParam<string>("cq", "");
  const [state, setState] = useUrlParam<string>("cstate", "all", STATE_FILTERS);
  const [page, setPage] = useState(1);
  const [openId, setOpenId] = useState<string>();

  const coverage = useMemo(() => buildCoverage(catalog.controls, catalog.links, runs), [catalog.controls, catalog.links, runs]);
  const outcomes = useMemo(() => outcomesByScenario(runs), [runs]);
  const openRow = coverage.find((row) => row.control.id === openId);
  const active = catalog.frameworks.find((item) => item.key === framework) ?? catalog.frameworks[0];
  const inFramework = useMemo(() => coverage.filter((row) => row.control.framework === active?.key), [coverage, active]);
  const summary = summarizeCoverage(inFramework);
  const rows = useMemo(() => {
    const q = query.trim().toLowerCase();
    return inFramework.filter((row) => (state === "all" || row.state === state) && `${row.control.id} ${row.control.title} ${row.control.category ?? ""}`.toLowerCase().includes(q));
  }, [inFramework, query, state]);
  const pages = Math.max(1, Math.ceil(rows.length / PAGE));
  const at = Math.min(page, pages);
  const visible = rows.slice((at - 1) * PAGE, at * PAGE);

  return (
    <main className="flex-1 overflow-y-auto" aria-label={t("검증 항목")}>
      <div className={`${PAGE_BODY} gap-4`}>
        {catalog.loaded && catalog.error ? (
          <div role="alert" className="rounded-lg border border-destructive/40 bg-destructive/10 px-6 py-10 text-center text-sm">
            <p className="m-0 font-medium text-destructive">{t("검증 항목을 불러오지 못했습니다")}</p>
            <p className="m-0 mt-1 break-words text-muted-foreground">{catalog.error}</p>
            <Button variant="outline" size="sm" className="mt-4" onClick={catalog.reload}>{t("다시 시도")}</Button>
          </div>
        ) : catalog.loaded && !catalog.available ? (
          <div className="rounded-lg border border-dashed border-border px-6 py-14 text-center text-sm text-muted-foreground">
            <p className="m-0 font-medium text-foreground">{t("검증 항목 카탈로그가 비어 있습니다")}</p>
            <p className="m-0 mt-1">{t("체크리스트 워크북을 가져오면 프레임워크 검증 항목과 시나리오 연결이 여기에 나타납니다.")}</p>
            <code className="mt-3 inline-block rounded bg-secondary px-2 py-1 text-xs">{t("uv run python scripts/import_controls.py --xlsx <체크리스트.xlsx>")}</code>
          </div>
        ) : (
          <>
            <FilterBar className="w-fit max-w-full">
            <span className="px-1 text-xs font-medium text-muted-foreground">{t("프레임워크")}</span>
            <Segmented
              role="tablist"
              label={t("프레임워크")}
              value={active?.key ?? ""}
              onChange={(key) => { setFramework(key); setPage(1); }}
              size="sm"
              options={catalog.frameworks.map((item) => ({ value: item.key, label: item.label, count: `${item.linked}/${item.total}` }))}
            />
            </FilterBar>

            <StatStrip>
              <Stat loaded={catalog.loaded} label={t("검증 항목")} value={String(summary.total)} sub={active?.label ?? ""} />
              <Stat loaded={catalog.loaded} label={t("시나리오 연결됨")} value={String(summary.linked)} sub={pct(summary.linkedRate)} />
              <Stat loaded={catalog.loaded} label={t("실행 결과 있음")} value={String(summary.tested)} tone="good" sub={pct(summary.testedRate)} />
            </StatStrip>

            <section className="surface" aria-label={t("검증 항목 목록")}>
              <div className="flex flex-wrap items-center gap-2 border-b border-border p-3">
                <Input className="max-w-xs" aria-label={t("검증 항목 검색")} placeholder={t("ID, 항목명, 분류 검색")} value={query} onChange={(event) => { setQuery(event.target.value); setPage(1); }} />
                <Select aria-label={t("연결 상태")} value={state} onChange={(event) => { setState(event.target.value); setPage(1); }}>
                  <option value="all">{t("모든 상태")}</option>
                  {(["unlinked", "untested", "tested"] as const).map((key) => <option key={key} value={key}>{STATE_LABELS[key]}</option>)}
                </Select>
                <span className="text-xs text-muted-foreground tabular-nums">{rows.length} / {t("{n}개", { n: inFramework.length })}</span>
                {!historyLoaded && <span className="text-xs text-muted-foreground">{t("Run 결과 불러오는 중…")}</span>}
              </div>
              <div className="overflow-x-auto">
                <Table className="w-full border-collapse text-sm">
                  <TableHeader>
                    <TableRow>
                      <TableHead>{t("검증 항목")}</TableHead>
                      <TableHead>{t("분류")}</TableHead>
                      <TableHead className="w-16" title={t("워크북의 중요도")}>{t("중요도")}</TableHead>
                      <TableHead>{t("연결된 시나리오")}</TableHead>
                      <TableHead className="w-40">{t("시나리오 실행 결과")}</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {visible.map((row) => (
                      <TableRow key={row.control.id} className="align-top">
                        <TableCell className="max-w-[28rem]">
                          <button type="button" onClick={() => setOpenId(row.control.id)} className="block max-w-full truncate border-0 bg-transparent p-0 text-left font-medium shadow-none hover:text-primary hover:underline">{row.control.title}</button>
                          <span className="block font-mono text-xs text-muted-foreground">{row.control.id}</span>
                        </TableCell>
                        <TableCell className="max-w-48 truncate text-muted-foreground" title={row.control.category ?? ""}>{row.control.category ?? "—"}</TableCell>
                        <TableCell>{row.control.severity ? <Badge tone={SEVERITY_TONE[row.control.severity] ?? "neutral"}>{t(SEVERITY_LABEL[row.control.severity] ?? row.control.severity)}</Badge> : <span className="text-muted-foreground">—</span>}</TableCell>
                        <TableCell>
                          {row.scenarios.length === 0 ? <span className="text-muted-foreground">—</span> : (
                            <span className="flex flex-wrap gap-1">
                              {row.scenarios.slice(0, 3).map((scenario) => (
                                <button key={scenario} type="button" onClick={() => onOpenScenario(scenario)} className="rounded border-0 bg-secondary px-1.5 py-0.5 font-mono text-xs shadow-none hover:bg-accent">{scenario}</button>
                              ))}
                              {row.scenarios.length > 3 && <span className="px-1 text-xs text-muted-foreground" title={row.scenarios.slice(3).join(", ")}>+{row.scenarios.length - 3}</span>}
                            </span>
                          )}
                        </TableCell>
                        <TableCell><Result row={row} /></TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
                {catalog.loaded && rows.length === 0 && <p className="m-0 px-3 py-12 text-center text-sm text-muted-foreground">{t("조건에 맞는 검증 항목이 없습니다.")}</p>}
              </div>
              {pages > 1 && <Paginator current={at} totalPages={pages} onChange={(_event: unknown, change: { page: number }) => setPage(change.page)} />}
            </section>
          </>
        )}
      </div>
      {openRow && <ControlDetailSheet row={openRow} framework={catalog.frameworks.find((item) => item.key === openRow.control.framework)} outcomes={outcomes} onClose={() => setOpenId(undefined)} onOpenScenario={onOpenScenario} />}
    </main>
  );
}
