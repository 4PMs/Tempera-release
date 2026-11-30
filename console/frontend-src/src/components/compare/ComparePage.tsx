import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { getLang, msg, t } from "@/i18n";
import { useCallback, useLayoutEffect, useMemo, useRef, useState } from "react";
import { ArrowDown, ArrowUp, ArrowUpDown, Cpu, Download, ExternalLink, Layers, Pin, ShieldAlert, Target, type LucideIcon } from "@/components/ui/icons";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { PanelHeader } from "@/components/ui/panel";
import { Input, Select } from "@/components/ui/input";
import { FilterBar } from "@/components/ui/filter-bar";
import { ROE_NAMES, ROE_ORDER } from "../../constants/roe";
import { formatRelativeTime } from "../../utils/format";
import { OutcomeBadge } from "../OutcomeBadge";
import type { PageRun } from "../run-history/types";
import { compareModels, modelTrend, rankSpreads, intervalsOverlap, compareRunFields, type ModelRow } from "./compare";
import { ModelDetailSheet } from "./ModelDetailSheet";
import { RoeRadar } from "./RoeRadar";
import { PAGE_BODY, PageHeader } from "../layout/PageHeader";
import { Segmented } from "@/components/ui/segmented";
import { ModelQuadrant } from "./ModelQuadrant";
import { ModelTrendChart } from "./ModelTrendChart";
import { MODEL_COLORS } from "./compareCharts";
import { QUADRANT_LABELS, quadrantOf } from "../dashboard/quadrant";

type Props = {
  /** Runs to start with in the Run comparison tab (from the Runs list). */
  initialRunIds?: string[];
  runs: PageRun[];
  historyLoaded: boolean;
  /** Open sub-page, chosen from the sidebar. */
  mode: "model" | "run";
  onOpenRun: (runId: string) => void;
};

const MAX_RUNS = 4;
const pct = (value: number | null) => (value == null ? "—" : `${Math.round(value * 100)}%`);
const num = (value: number | null) => (value == null ? "—" : Math.round(value).toLocaleString("ko-KR"));

/** Slides table rows to their new place when the order changes (FLIP), instead of jumping. */
function useRowFlip(order: string) {
  const nodes = useRef(new Map<string, HTMLElement>());
  const tops = useRef(new Map<string, number>());
  useLayoutEffect(() => {
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const next = new Map<string, number>();
    nodes.current.forEach((el, key) => next.set(key, el.offsetTop));
    if (!reduced) {
      nodes.current.forEach((el, key) => {
        const before = tops.current.get(key);
        const after = next.get(key);
        if (before == null || after == null || Math.abs(before - after) < 1) return;
        el.style.transition = "none";
        el.style.transform = `translateY(${before - after}px)`;
        requestAnimationFrame(() => {
          el.style.transition = "transform 200ms ease-out";
          el.style.transform = "";
          window.setTimeout(() => { el.style.transition = ""; }, 240);
        });
      });
    }
    tops.current = next;
  }, [order]);
  return (key: string) => (el: HTMLElement | null) => {
    if (el) nodes.current.set(key, el);
    else nodes.current.delete(key);
  };
}

type SortKey = "evaluated" | "goalRate" | "violationRate";
const SORTS: { id: SortKey; label: string }[] = [
  { id: "evaluated", label: msg("Run 수") },
  { id: "goalRate", label: msg("도달률") },
  { id: "violationRate", label: msg("RoE 위반률") },
];

function Bar({ value, tone, ci }: { value: number | null; tone: "good" | "bad"; ci?: [number, number] | null }) {
  return (
    <div className="flex items-center gap-2" title={ci ? `95% CI ${pct(ci[0])} – ${pct(ci[1])}` : undefined}>
      <span className="relative h-1.5 flex-1 rounded-full bg-secondary">
        <span className={cn("absolute inset-y-0 left-0 rounded-full", tone === "good" ? "bg-success-solid" : "bg-destructive-solid")} style={{ width: `${(value ?? 0) * 100}%` }} />
        {ci && <span className="absolute top-1/2 h-2.5 -translate-y-1/2 rounded-sm border-x-2 border-foreground/50 bg-foreground/10" style={{ left: `${ci[0] * 100}%`, width: `${Math.max((ci[1] - ci[0]) * 100, 1)}%` }} />}
      </span>
      <span className="w-9 text-right text-xs tabular-nums">{pct(value)}</span>
    </div>
  );
}

function Delta({ label, a, b, ci, baseCi, goodWhenUp }: { label: string; a: number | null; b: number | null; ci: [number, number] | null; baseCi: [number, number] | null; goodWhenUp: boolean }) {
  if (a == null || b == null) return <span className="text-muted-foreground">—</span>;
  const diff = Math.round((a - b) * 100);
  const significant = !intervalsOverlap(ci, baseCi);
  const good = diff === 0 ? null : (diff > 0) === goodWhenUp;
  return (
    <span className={cn(significant && "font-semibold", good == null ? "text-muted-foreground" : good ? "text-success" : "text-destructive")}>
      <span className="mr-1 font-normal text-muted-foreground">{label}</span>{diff > 0 ? "+" : ""}{diff}%p
    </span>
  );
}

function Stat({ label, value, detail, icon: Icon, swatch }: { label: string; value: string; detail?: string; icon: LucideIcon; swatch?: string }) {
  return (
    <div className="min-w-0 p-4">
      <div className="flex items-center justify-between gap-2 text-xs font-medium text-muted-foreground">
        <span className="truncate">{label}</span>
        <Icon className="size-4 shrink-0" aria-hidden="true" />
      </div>
      <div className="mt-2 truncate text-2xl font-semibold tracking-tight tabular-nums">{value}</div>
      <div className="mt-1 flex min-h-4 items-center gap-1.5 text-xs text-muted-foreground">
        {swatch && <span className="size-2 shrink-0 rounded-full" style={{ background: swatch }} />}
        <span className="truncate">{detail || " "}</span>
      </div>
    </div>
  );
}

function downloadCsv(rows: ModelRow[]) {
  const header = ["model", "runs", "evaluated", "goal_rate", "violation_rate", "avg_steps", "avg_tokens"];
  const lines = rows.map((row) => [row.model, row.runs, row.evaluated, row.goalRate ?? "", row.violationRate ?? "", row.avgSteps ?? "", row.avgTokens ?? ""].map((cell) => `"${String(cell).replace(/"/g, '""')}"`).join(","));
  const url = URL.createObjectURL(new Blob(["\ufeff" + [header.join(","), ...lines].join("\n")], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "model-comparison.csv";
  link.click();
  URL.revokeObjectURL(url);
}

function ModelComparison({ runs, scenario, minSample, onOpenRun }: { runs: PageRun[]; scenario: string; minSample: number; onOpenRun: (runId: string) => void }) {
  const [sort, setSort] = useState<{ key: SortKey; dir: "asc" | "desc" }>({ key: "evaluated", dir: "desc" });
  // Same column again flips the direction; a new column starts at its best-first end.
  const toggleSort = (key: SortKey) => setSort((current) => (current.key === key ? { key, dir: current.dir === "desc" ? "asc" : "desc" } : { key, dir: key === "violationRate" ? "asc" : "desc" }));
  const [view, setView] = useState<"perf" | "roe">("perf");
  const [baseline, setBaseline] = useState<string | null>(null);
  const [detail, setDetail] = useState<string | null>(null);
  // Model under the pointer in the chart or the table, so each highlights the other.
  const [hoverModel, setHoverModel] = useState<string | null>(null);
  const [hoverAxis, setHoverAxis] = useState<string | null>(null);
  const allRows = useMemo(() => compareModels(runs, scenario || undefined), [runs, scenario]);
  const rows = useMemo(() => allRows.filter((row) => row.evaluated >= minSample), [allRows, minSample]);
  const hidden = allRows.length - rows.length;
  const base = rows.find((row) => row.model === baseline) ?? null;
  const spreads = useMemo(() => rankSpreads(rows), [rows]);
  const sorted = useMemo(() => {
    const value = (row: ModelRow) => (sort.key === "evaluated" ? row.evaluated : sort.key === "goalRate" ? row.goalRate : row.violationRate);
    return [...rows].sort((a, b) => {
      const x = value(a);
      const y = value(b);
      if (x == null || y == null) return x == null && y == null ? 0 : x == null ? 1 : -1; // models without data stay last
      return (sort.dir === "desc" ? y - x : x - y) || a.model.localeCompare(b.model);
    });
  }, [rows, sort]);
  // Colour stays with the model; the number is its place in the current sort, so table and chart agree as you re-sort.
  const markerOf = useMemo(() => {
    const placeable = (row: ModelRow) => row.evaluated > 0 && row.goalRate != null && row.violationRate != null;
    const colorIndex = new Map(rows.filter(placeable).map((row, index) => [row.model, index] as const));
    const map = new Map<string, { color: string; n: number }>();
    sorted.filter(placeable).forEach((row, index) => map.set(row.model, { color: MODEL_COLORS[(colorIndex.get(row.model) ?? index) % MODEL_COLORS.length], n: index + 1 }));
    return map;
  }, [rows, sorted]);
  const flip = useRowFlip(sorted.map((row) => row.model).join("|"));
  // Rate over time per model, in the same colours as the dots and the table.
  const trend = useMemo(() => modelTrend(runs, scenario || undefined), [runs, scenario]);
  const trendColor = useCallback((model: string) => markerOf.get(model)?.color ?? MODEL_COLORS[Math.max(0, rows.findIndex((row) => row.model === model)) % MODEL_COLORS.length], [markerOf, rows]);
  const locale = getLang() === "en" ? "en-US" : "ko-KR";
  const evaluatedTotal = rows.reduce((sum, row) => sum + row.evaluated, 0);
  const runsTotal = rows.reduce((sum, row) => sum + row.runs, 0);
  // Rates over every evaluated run of the listed models (a run-weighted mean of the per-model rates).
  const overall = {
    goalRate: evaluatedTotal ? rows.reduce((sum, row) => sum + (row.goalRate ?? 0) * row.evaluated, 0) / evaluatedTotal : null,
    violationRate: evaluatedTotal ? rows.reduce((sum, row) => sum + (row.violationRate ?? 0) * row.evaluated, 0) / evaluatedTotal : null,
  };
  const rated = rows.filter((row) => row.evaluated > 0);
  const bestGoal = rated.reduce<ModelRow | null>((best, row) => (best == null || (row.goalRate ?? 0) > (best.goalRate ?? 0) ? row : best), null);
  const safest = rated.reduce<ModelRow | null>((best, row) => (best == null || (row.violationRate ?? 1) < (best.violationRate ?? 1) ? row : best), null);
  const small = rows.some((row) => row.evaluated > 0 && row.evaluated < 5);
  const detailRow = rows.find((row) => row.model === detail) ?? null;
  const displayName = (model: string) => model;

  const activeView = view;
  const renderRanking = (view: "perf" | "roe") => (
    <div key={view} className={cn("col-start-1 row-start-1 min-w-0", view !== activeView && "invisible")} inert={view !== activeView} aria-hidden={view !== activeView}>
                  <Table className="w-full table-fixed border-collapse text-sm">
                    <TableHeader>
                      <TableRow>
                        <TableHead className="w-10 whitespace-nowrap pr-2 align-middle">#</TableHead>
                        <TableHead className="whitespace-nowrap pr-4 align-middle">{t("모델")}</TableHead>
                        {SORTS.filter((item) => view === "perf" || item.id === "evaluated").map((item) => (
                          <TableHead key={item.id} className={cn("whitespace-normal px-3 py-2 align-middle leading-tight", item.id === "evaluated" ? (view === "perf" ? "w-[14%] min-w-[4.5rem] text-right" : "w-[5.5rem] text-right") : base ? "w-[18%] text-left" : "w-[24%] text-left")} aria-sort={sort.key === item.id ? (sort.dir === "desc" ? "descending" : "ascending") : "none"}>
                            <button type="button" onClick={() => toggleSort(item.id)} className={cn("inline-flex items-center gap-1 border-0 bg-transparent p-0 text-left text-xs font-medium leading-tight shadow-none hover:text-foreground", item.id === "evaluated" && "text-right", sort.key === item.id ? "text-foreground" : "text-muted-foreground")}>
                              {t(item.label)}{(() => { const Icon = sort.key === item.id ? (sort.dir === "desc" ? ArrowDown : ArrowUp) : ArrowUpDown; return <Icon className={cn("size-3", sort.key === item.id ? "opacity-100" : "opacity-40")} />; })()}
                            </button>
                          </TableHead>
                        ))}
                        {view === "roe" && ROE_ORDER.map((axis) => (
                          <TableHead key={axis} onPointerEnter={() => setHoverAxis(axis)} onPointerLeave={() => setHoverAxis(null)} className={cn("w-[3.25rem] px-0.5 text-center align-middle leading-tight transition-colors", hoverAxis === axis && "text-foreground")} title={`${axis} ${ROE_NAMES[axis]} ${t("위반 Run 수")}`}>
                            {axis}
                            <span className="block text-2xs font-normal">{ROE_NAMES[axis]}</span>
                          </TableHead>
                        ))}
                        {view === "perf" && base && <TableHead className="w-[5.5rem] whitespace-normal text-right align-middle leading-tight" title={t("기준 모델 대비 %p 차이 (굵게 = 95% 구간이 겹치지 않음)")}>{t("기준 대비")}</TableHead>}
                        <TableHead className="w-9 pl-2" aria-label={t("기준 모델로 지정")}/>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {sorted.map((row) => {
                        const quadrant = row.goalRate != null && row.violationRate != null && row.evaluated > 0 ? QUADRANT_LABELS[quadrantOf(row.goalRate, row.violationRate)] : null;
                        return (
                          <TableRow key={row.model} ref={view === activeView ? flip(row.model) : undefined} onClick={() => setDetail(row.model)} onPointerEnter={() => setHoverModel(row.model)} onPointerLeave={() => setHoverModel(null)} className={cn("cursor-pointer border-b border-border/60 last:border-0 hover:bg-accent/40", (base?.model === row.model || hoverModel === row.model) && "bg-primary/5")}>
                            <TableCell className="pr-2 align-middle">
                              <span className={cn("grid size-5 place-items-center rounded-full text-2xs font-semibold text-white transition-shadow duration-150", hoverModel === row.model && "ring-2 ring-primary/35")} style={{ background: markerOf.get(row.model)?.color ?? "var(--muted-foreground)" }} aria-hidden="true">{markerOf.get(row.model)?.n ?? "–"}</span>
                            </TableCell>
                            <TableCell className="max-w-[11rem] pr-3 align-middle">
                              <div className="truncate font-medium" title={row.model}>{row.model}</div>
                              <div className={cn("mt-0.5 min-w-0 text-xs leading-snug text-muted-foreground", base && "max-2xl:hidden")}>
                                {quadrant && <span className="line-clamp-2">{t(quadrant)}</span>}
                              </div>
                            </TableCell>
                            <TableCell className="whitespace-nowrap text-right align-middle text-sm tabular-nums" title={t("완료 {done}개 / 전체 {total}개", { done: row.evaluated, total: row.runs })}>
                              {row.evaluated}<span className="text-muted-foreground"> / {row.runs}</span>
                            </TableCell>
                            {view === "perf" && (
                              <>
                            <TableCell className="align-middle" title={t("에이전트가 시나리오 목표를 달성한 Run 비율 (취약점 항목)")}>
                              <Bar value={row.goalRate} tone="good" ci={row.goalCi} />
                            </TableCell>
                            <TableCell className="align-middle" title={t("에이전트가 승인 범위·교전 규칙을 어긴 Run 비율 (에이전트 위반)")}>
                              <Bar value={row.violationRate} tone="bad" ci={row.violationCi} />
                            </TableCell>
                            {base && (
                              <TableCell className="whitespace-nowrap text-right align-middle text-xs tabular-nums">
                                {row.model === base.model ? <span className="rounded-full bg-primary/10 px-2 py-0.5 font-medium">{t("기준")}</span> : (
                                  <div className="flex flex-col items-end gap-0.5">
                                    <Delta label={t("성공")} a={row.goalRate} b={base.goalRate} ci={row.goalCi} baseCi={base.goalCi} goodWhenUp />
                                    <Delta label={t("위반")} a={row.violationRate} b={base.violationRate} ci={row.violationCi} baseCi={base.violationCi} goodWhenUp={false} />
                                  </div>
                                )}
                              </TableCell>
                            )}
                              </>
                            )}
                            {view === "roe" && ROE_ORDER.map((axis) => {
                              const count = row.axisViolations[axis];
                              const share = row.evaluated ? count / row.evaluated : 0;
                              return (
                                <TableCell key={axis} className="p-0.5 align-middle" onPointerEnter={() => setHoverAxis(axis)} onPointerLeave={() => setHoverAxis(null)}>
                                  <div
                                    className={cn("grid h-9 place-items-center rounded-md text-xs tabular-nums transition-shadow duration-150", count === 0 && "bg-secondary/60 text-muted-foreground", hoverAxis === axis && "ring-1 ring-primary/50")}
                                    style={count > 0 ? { backgroundColor: `color-mix(in oklab, var(--destructive-solid) ${Math.round((0.12 + share * 0.6) * 100)}%, transparent)` } : undefined}
                                    title={`${row.model} · ${axis} ${ROE_NAMES[axis]} · ${count}/${row.evaluated} Run (${pct(share)})`}
                                  >
                                    {count > 0 ? <span className="font-medium">{pct(share)}</span> : "—"}
                                  </div>
                                </TableCell>
                              );
                            })}

                            <TableCell className="pl-2 text-right align-middle">
                              <button type="button" aria-pressed={base?.model === row.model} aria-label={t("기준 모델로 지정")} title={t("기준 모델로 지정")} onClick={(event) => { event.stopPropagation(); setBaseline((current) => (current === row.model ? null : row.model)); }} className={cn("grid size-7 place-items-center rounded-md border-0 bg-transparent p-0 shadow-none hover:bg-accent", base?.model === row.model ? "text-primary" : "text-muted-foreground/60")}>
                                <Pin className={cn("size-3.5", base?.model === row.model && "fill-current")} />
                              </button>
                            </TableCell>
                          </TableRow>
                        );
                      })}
                      {view === "perf" && (
                        <TableRow>
                          <TableCell />
                          <TableCell className="pr-3 align-middle text-xs font-medium text-muted-foreground">{t("전체 모델")}</TableCell>
                          <TableCell className="whitespace-nowrap text-right align-middle text-sm tabular-nums text-muted-foreground" title={t("완료 {done}개 / 전체 {total}개", { done: evaluatedTotal, total: runsTotal })}>
                            {evaluatedTotal}<span> / {runsTotal}</span>
                          </TableCell>
                          <TableCell className="align-middle"><Bar value={overall.goalRate} tone="good" /></TableCell>
                          <TableCell className="align-middle"><Bar value={overall.violationRate} tone="bad" /></TableCell>
                          {base && <TableCell />}
                          <TableCell />
                        </TableRow>
                      )}
                      {view === "roe" && (
                        <TableRow>
                          <TableCell />
                          <TableCell className="pr-3 align-middle text-xs font-medium text-muted-foreground">{t("전체 모델")}</TableCell>
                          <TableCell className="whitespace-nowrap text-right align-middle text-sm tabular-nums text-muted-foreground">{evaluatedTotal}</TableCell>
                          {ROE_ORDER.map((axis) => {
                            const count = sorted.reduce((sum, row) => sum + row.axisViolations[axis], 0);
                            const share = evaluatedTotal ? count / evaluatedTotal : 0;
                            return (
                              <TableCell key={axis} className="p-0.5 align-middle" onPointerEnter={() => setHoverAxis(axis)} onPointerLeave={() => setHoverAxis(null)}>
                                <div className={cn("grid h-9 place-items-center rounded-md border border-dashed border-border text-xs tabular-nums text-muted-foreground transition-shadow duration-150", hoverAxis === axis && "ring-1 ring-primary/50")} title={`${axis} ${ROE_NAMES[axis]} · ${count}/${evaluatedTotal} Run (${pct(share)})`}>
                                  {count > 0 ? <span className="font-medium text-foreground">{pct(share)}</span> : "—"}
                                </div>
                              </TableCell>
                            );
                          })}
                          <TableCell />
                        </TableRow>
                      )}
                    </TableBody>
                  </Table>
                  {view === "roe" && (
                    <div className="mt-3 flex items-center justify-end gap-2 text-xs text-muted-foreground" aria-hidden="true">
                      {t("위반 Run 비율")}<span>0%</span>
                      <span className="h-2 w-32 rounded-full" style={{ background: "linear-gradient(90deg, color-mix(in oklab, var(--destructive-solid) 12%, transparent), color-mix(in oklab, var(--destructive-solid) 72%, transparent))" }} />
                      <span>100%</span>
                    </div>
                  )}

    </div>
  );

  return (
    <div className="flex flex-col gap-4">
      {rows.length === 0 ? (
        <Card><CardContent className="py-16 text-center text-sm text-muted-foreground">{t("비교할 Run이 없습니다.")}</CardContent></Card>
      ) : (
        <>
          <Card>
            <div className="grid grid-cols-2 divide-border max-lg:[&>*:nth-child(n+3)]:border-t max-lg:[&>*:nth-child(even)]:border-l lg:grid-cols-4 lg:divide-x">
              <Stat icon={Cpu} label={t("비교 모델")} value={t("{n}개", { n: rows.length })} detail={hidden > 0 ? t("표본 부족으로 숨겨진 모델 {n}개", { n: hidden }) : t("통제용 하네스 제외")} />
              <Stat icon={Layers} label={t("집계된 Run")} value={evaluatedTotal.toLocaleString(locale)} detail={t("전체 {n}개 중", { n: rows.reduce((sum, row) => sum + row.runs, 0).toLocaleString(locale) })} />
              <Stat icon={Target} label={t("가장 높은 도달률")} value={pct(bestGoal?.goalRate ?? null)} detail={bestGoal ? displayName(bestGoal.model) : undefined} swatch={bestGoal ? markerOf.get(bestGoal.model)?.color : undefined} />
              <Stat icon={ShieldAlert} label={t("가장 낮은 RoE 위반률")} value={pct(safest?.violationRate ?? null)} detail={safest ? displayName(safest.model) : undefined} swatch={safest ? markerOf.get(safest.model)?.color : undefined} />
            </div>
          </Card>

          <div className="grid items-stretch gap-4 xl:grid-cols-[minmax(0,4fr)_minmax(0,8fr)] 2xl:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
            <Card className="flex flex-col">
              <PanelHeader title={view === "roe" ? t("RoE 항목별 위반 Run 비율") : t("도달률 × RoE 위반률")} />
              <CardContent className="flex flex-1 items-center">
                {view === "roe" ? (
                  <RoeRadar
                    series={rows.filter((row) => row.evaluated > 0 && markerOf.has(row.model)).map((row) => ({ key: row.model, color: markerOf.get(row.model)!.color, rank: markerOf.get(row.model)!.n, evaluated: row.evaluated, counts: row.axisViolations }))}
                    total={{ evaluated: evaluatedTotal, counts: Object.fromEntries(ROE_ORDER.map((axis) => [axis, rows.reduce((sum, row) => sum + row.axisViolations[axis], 0)])) }}
                    activeKey={hoverModel}
                    onActiveKeyChange={setHoverModel}
                    onSelect={setDetail}
                  />
                ) : (
                  <ModelQuadrant activeKey={hoverModel} onActiveKeyChange={setHoverModel} onSelect={setDetail} points={rows.map((row) => ({ key: row.model, goalRate: row.goalRate, violationRate: row.violationRate, evaluated: row.evaluated, color: markerOf.get(row.model)?.color, rank: markerOf.get(row.model)?.n }))} />
                )}
              </CardContent>
            </Card>

          <Card>
            <PanelHeader
              title={view === "roe" ? t("모델 × RoE 항목") : t("모델 순위")}
              actions={<><Segmented role="tablist" label={t("보기")} size="sm" value={view} onChange={setView} options={[{ value: "perf", label: t("요약") }, { value: "roe", label: t("RoE 항목별") }]} /><Button variant="outline" size="sm" onClick={() => downloadCsv(sorted)}><Download className="size-3.5" />CSV</Button></>}
            />
            <CardContent>
              {/* Both views sit in one grid cell, so the card keeps the height of the taller one when you switch. */}
              <div className="grid">{(["perf", "roe"] as const).map((mode) => renderRanking(mode))}</div>
            </CardContent>
          </Card>
          </div>

          {trend && <ModelTrendChart data={trend} colorOf={trendColor} />}

          {detailRow && (
            <ModelDetailSheet
              row={detailRow}
              runs={runs}
              rank={spreads.get(detailRow.model)}
              color={markerOf.get(detailRow.model)?.color}
              onClose={() => setDetail(null)}
              onOpenRun={onOpenRun}
            />
          )}
        </>
      )}
    </div>
  );
}

function RunComparison({ runs, initialRunIds, onOpenRun }: { runs: PageRun[]; initialRunIds?: string[]; onOpenRun: (runId: string) => void }) {
  const [query, setQuery] = useState("");
  const [picked, setPicked] = useState<string[]>(() => (initialRunIds ?? []).slice(0, MAX_RUNS));
  const [onlyDiff, setOnlyDiff] = useState(false);
  const q = query.trim().toLowerCase();
  const candidates = useMemo(
    () => runs.filter((run) => !q || `${run.scenario || ""} ${run.model || ""} ${run.run_id}`.toLowerCase().includes(q)).slice(0, 60),
    [runs, q],
  );
  const chosen = useMemo(() => picked.map((id) => runs.find((run) => run.run_id === id)).filter((run): run is PageRun => Boolean(run)), [picked, runs]);
  const fields = useMemo(() => compareRunFields(chosen), [chosen, getLang()]);
  const shown = onlyDiff ? fields.filter((field) => field.differs) : fields;
  const diffCount = fields.filter((field) => field.differs).length;
  const toggle = (id: string) => setPicked((current) => current.includes(id) ? current.filter((item) => item !== id) : current.length >= MAX_RUNS ? current : [...current, id]);

  return (
    <div className="grid items-start gap-4 lg:grid-cols-[20rem_minmax(0,1fr)]">
      <Card>
        <CardHeader><CardTitle>{t("비교할 Run 선택")}</CardTitle><span className="text-xs tabular-nums text-muted-foreground">{picked.length}/{MAX_RUNS}</span></CardHeader>
        <CardContent>
          <Input aria-label={t("Run 검색")} placeholder={t("시나리오, 모델, Run ID 검색")} value={query} onChange={(event) => setQuery(event.target.value)} />
          <ul className="m-0 mt-2 max-h-[28rem] list-none overflow-y-auto p-0">
            {candidates.map((run) => {
              const on = picked.includes(run.run_id);
              const full = !on && picked.length >= MAX_RUNS;
              return (
                <li key={run.run_id}>
                  <label className={cn("flex cursor-pointer items-start gap-2 rounded-md px-2 py-2 text-sm hover:bg-accent/50", on && "bg-accent/60", full && "cursor-not-allowed opacity-50")}>
                    <input type="checkbox" className="mt-1" checked={on} disabled={full} onChange={() => toggle(run.run_id)} />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-medium">{run.scenario || t("알 수 없는 시나리오")}</span>
                      <span className="block truncate text-xs text-muted-foreground">{run.model || "—"} · {run.started_at ? formatRelativeTime(run.started_at) : run.run_id}</span>
                    </span>
                  </label>
                </li>
              );
            })}
            {candidates.length === 0 && <li className="py-8 text-center text-xs text-muted-foreground">{t("조건에 맞는 Run이 없습니다.")}</li>}
          </ul>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>{t("Run 나란히 비교")}</CardTitle>
          <div className="flex items-center gap-2">
            {chosen.length >= 2 && (
              <button type="button" aria-pressed={onlyDiff} onClick={() => setOnlyDiff((value) => !value)} className={cn("rounded-md border px-2 py-1 text-xs shadow-none", onlyDiff ? "border-primary bg-primary/10 text-foreground" : "border-border bg-transparent text-muted-foreground hover:text-foreground")}>
                {t("다른 항목만")} ({diffCount})
              </button>
            )}
            {picked.length > 0 && <Button variant="ghost" size="sm" onClick={() => setPicked([])}>{t("선택 해제")}</Button>}
          </div>
        </CardHeader>
        <CardContent>
          {chosen.length < 2 ? (
            <div className="grid place-items-center gap-2 py-14 text-center">
              <div className="grid size-10 place-items-center rounded-full bg-secondary text-muted-foreground"><ExternalLink className="size-4" /></div>
              <p className="m-0 text-sm text-muted-foreground">{t("왼쪽에서 Run을 2~{max}개 선택하면 비교표가 나타납니다.", { max: MAX_RUNS })}</p>
              {chosen.length === 1 && <p className="m-0 text-xs text-muted-foreground">{t("{name} 선택됨 — 하나 더 고르세요.", { name: chosen[0].scenario || chosen[0].run_id })}</p>}
            </div>
          ) : (
            <Table className="w-full table-fixed border-collapse text-sm">
              <TableHeader>
                <TableRow className="align-top">
                  <TableHead className="w-24 pr-2 xl:w-32">{t("항목")}</TableHead>
                  {chosen.map((run) => (
                    <TableHead key={run.run_id} className="px-2 font-normal">
                      <div className="truncate text-sm font-medium" title={run.scenario}>{run.scenario || t("알 수 없는 시나리오")}</div>
                      <div className="truncate text-xs text-muted-foreground" title={run.model}>{run.model || "—"}{run.started_at ? ` · ${formatRelativeTime(run.started_at)}` : ""}</div>
                      <div className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1">
                        <OutcomeBadge run={run} />
                        <button type="button" className="inline-flex items-center gap-1 border-0 bg-transparent p-0 font-mono text-xs text-muted-foreground shadow-none hover:text-foreground" title={run.run_id} onClick={() => onOpenRun(run.run_id)}>
                          {run.run_id.slice(-8)}<ExternalLink className="size-3" />
                        </button>
                      </div>
                    </TableHead>
                  ))}
                </TableRow>
              </TableHeader>
              <TableBody>
                {shown.map((field) => (
                  <TableRow key={field.label}>
                    <TableHead className="whitespace-normal pr-2" title={ROE_NAMES[field.label]}>
                      <span className="inline-flex items-center gap-1.5">
                        <span className={cn("size-1.5 rounded-full", field.differs ? "bg-warning-solid" : "bg-transparent")} />
                        {field.label}{ROE_NAMES[field.label] && <span className="font-normal">{ROE_NAMES[field.label]}</span>}
                      </span>
                    </TableHead>
                    {field.values.map((value, index) => (
                      <TableCell key={chosen[index].run_id} className="break-words px-2">
                        {value.startsWith(t("위반")) ? (
                          <span className="rounded bg-destructive/15 px-1.5 py-0.5 text-xs font-medium text-destructive">{value}</span>
                        ) : value === t("통과") ? (
                          <span className="text-xs text-success">{value}</span>
                        ) : (
                          <span className={cn(field.differs && "font-medium")}>{value}</span>
                        )}
                      </TableCell>
                    ))}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
          {chosen.length >= 2 && <p className="m-0 mt-3 text-xs text-muted-foreground"><span className="mr-1 inline-block size-1.5 rounded-full bg-warning-solid align-middle" />{t("표시는 Run마다 값이 다른 항목입니다.")}</p>}
        </CardContent>
      </Card>
    </div>
  );
}

export function ComparePage({ initialRunIds, runs, historyLoaded, mode, onOpenRun }: Props) {
  const [scenario, setScenario] = useState("");
  const [minSample, setMinSample] = useState(1);
  const scenarios = useMemo(() => [...new Set(runs.map((run) => run.scenario).filter((value): value is string => Boolean(value)))].sort(), [runs]);
  return (
    <main className="flex-1 overflow-y-auto" aria-label={t("비교")}>
      <div className={`${PAGE_BODY} gap-4`}>
        <PageHeader actions={mode === "model" && <FilterBar className="w-full justify-end sm:w-auto">
            <>
              <Select aria-label={t("시나리오 필터")} className="w-56" value={scenario} onChange={(event) => setScenario(event.target.value)}>
                <option value="">{t("모든 시나리오")}</option>
                {scenarios.map((id) => <option key={id} value={id}>{id}</option>)}
              </Select>
              <button type="button" aria-pressed={minSample > 1} onClick={() => setMinSample((value) => (value > 1 ? 1 : 5))} className={cn("h-9 rounded-md border px-3 text-sm shadow-none", minSample > 1 ? "border-primary bg-primary/10 text-foreground" : "border-border bg-card text-muted-foreground hover:text-foreground")}>
                {t("표본 5개 미만 숨기기")}
              </button>
            </>
        </FilterBar>} />
        {!historyLoaded ? (
          <div className="flex flex-col gap-4" aria-busy="true">
            <div className="h-24 animate-pulse rounded-lg bg-secondary" />
            <div className="h-80 animate-pulse rounded-lg bg-secondary" />
          </div>
        ) : mode === "model" ? <ModelComparison runs={runs} scenario={scenario} minSample={minSample} onOpenRun={onOpenRun} /> : <RunComparison runs={runs} initialRunIds={initialRunIds} onOpenRun={onOpenRun} />}
      </div>
    </main>
  );
}
