import { useEffect, useMemo, useRef, useState } from "react";
import { Checkbox as KitCheckbox, Search as KitSearch, Select as KitSelect } from "@/components/ui/kit";
import { Check, Copy, Download, Maximize2, Minimize2, RefreshCw, Tag } from "@/components/ui/icons";
import { FacetSelect } from "@/components/ui/facet-select";
import { Segmented } from "@/components/ui/segmented";
import { TechniqueTable } from "./TechniqueTable";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Hint } from "@/components/ui/hint";
import { api } from "../../api/client";
import { rangeQuery, useTimeRange } from "../../lib/timeRange";
import { Input, Select } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Sheet } from "@/components/ui/sheet";
import { PAGE_BODY } from "../layout/PageHeader";
import { AttackMatrix } from "./AttackMatrix";
import { TechniqueSheet } from "./TechniqueSheet";
import { mapConsoleRuns, STEP_STATUS_LABEL, summarizeRuns, withTaggedSteps, type ActionTag, type BenchRun, type StepStatus } from "./runsData";
import { buildLayers, layerCsv, STATUS_HEX, toNavigatorLayer, type Layer } from "./layers";
import type { PageRun } from "../run-history/types";
import type { Scenario } from "../scenario/types";
import { useEnvironment } from "../../app/environment";
import { isActiveRunStatus } from "../../constants/status";
import { logicalEnvironmentOf } from "../environments/logicalEnvironment";

const FLOW_STATUSES: StepStatus[] = ["goal", "violation", "blocked", "allowed"];

/** The key of the layer, set above the matrix as VECTR sets its heat map: a bar of coloured steps with the name of each above it. */
function Legend({ layer }: { layer: Layer }) {
  const step = (label: string, color: string | null, key: string) => (
    <div key={key} className="flex flex-col gap-1 text-xs text-muted-foreground">
      <span className="whitespace-nowrap">{label}</span>
      <i className={cn("block h-2.5 w-24 rounded-sm", !color && "border border-dashed border-border")} style={color ? { backgroundColor: color } : undefined} aria-hidden />
    </div>
  );
  if (layer.kind === "flow") return <div className="flex flex-wrap items-end gap-2">{FLOW_STATUSES.map((status) => step(t(STEP_STATUS_LABEL[status]), STATUS_HEX[status], status))}<span className="pb-px text-xs text-muted-foreground/70">{t("숫자 = 단계 순서")}</span></div>;
  if (layer.kind === "buckets" && layer.buckets) return <div className="flex flex-wrap items-end gap-1">{step(t("사용 안 됨"), null, "none")}{layer.buckets.map((bucket) => step(t(bucket.label), bucket.color, bucket.label))}</div>;
  return (
    <div className="flex items-end gap-2 text-xs text-muted-foreground">
      <span className="tabular-nums">{layer.gradient.minValue}</span>
      <Hint label={layer.name} detail={layer.description}>
        <span className="h-2.5 w-40 cursor-help rounded-sm border border-border" style={{ background: `linear-gradient(90deg, ${layer.gradient.colors.join(", ")})` }} aria-label={layer.name} role="img" />
      </Hint>
      <span className="tabular-nums">{layer.gradient.maxValue}</span>
    </div>
  );
}

/**
 * MITRE ATT&CK — a Navigator-style matrix driven by layers. Each layer scores and colors the
 * techniques one way (coverage, reach, RoE violations, per model, or a single Run's
 * step path); switch layers to re-read the matrix, inspect a cell, and export the layer as
 * official Navigator JSON. Built from the real Runs' tagged actions.
 */
export function AttackPage({ runs = [], scenarios = [], historyLoaded = false, initialTechnique, initialRunId, onOpenRun }: { runs?: PageRun[]; scenarios?: Scenario[]; historyLoaded?: boolean; initialTechnique?: string; initialRunId?: string; onOpenRun?: (runId: string) => void }) {
  const { environment } = useEnvironment();
  const scenarioEnvironments = useMemo(() => new Map(scenarios.flatMap((item) => item.environment ? [[item.id, item.environment] as const] : [])), [scenarios]);
  const logicalNames = useMemo(() => new Set(scenarioEnvironments.values()), [scenarioEnvironments]);
  const baseRuns = useMemo(() => historyLoaded ? mapConsoleRuns(!environment || environment === "__all__" ? runs : runs.filter((run) => logicalEnvironmentOf(run, scenarioEnvironments, logicalNames) === environment), scenarios) : [], [historyLoaded, runs, scenarios, environment, scenarioEnvironments, logicalNames]);
  // Per-step technique tags come from the Runs' actions: one call returns every Run's tagged actions (`taggedByRun`).
  const [taggedByRun, setTaggedByRun] = useState<Map<string, ActionTag[]> | null>(null);
  const [taggedTruncated, setTaggedTruncated] = useState(false);
  const [taggedError, setTaggedError] = useState(false);
  const timeRange = useTimeRange();
  const sourceRuns = useMemo(() => baseRuns.map((run) => {
    // A Run the matrix call did not return has no tagged action: it is loaded and step-less, not still loading.
    const actions = taggedByRun ? taggedByRun.get(run.runId) ?? [] : undefined;
    return actions ? withTaggedSteps(run, actions) : run;
  }), [baseRuns, taggedByRun]);
  // Which Runs the matrix is made of: by scenario, model and kind of Run (VECTR's assessments and campaigns), and how often a technique must have been used.
  const [scenarioSet, setScenarioSet] = useState<Set<string>>(new Set());
  const [modelSet, setModelSet] = useState<Set<string>>(new Set());
  const [kindSet, setKindSet] = useState<Set<string>>(new Set());
  const [minRuns, setMinRuns] = useState(1);
  const [mode, setMode] = useState<"matrix" | "table">("matrix");
  const scopedRuns = useMemo(() => (sourceRuns.filter((run) => (scenarioSet.size === 0 || scenarioSet.has(run.scenario)) && (modelSet.size === 0 || modelSet.has(run.model)) && (kindSet.size === 0 || kindSet.has(run.runProfile ?? "benchmark")))), [sourceRuns, scenarioSet, modelSet, kindSet]);
  const layers = useMemo(() => buildLayers(scopedRuns), [scopedRuns]);
  const facet = (pick: (run: BenchRun) => string, label: (run: BenchRun) => string) => { const map = new Map<string, { label: string; count: number }>(); for (const run of sourceRuns) { const key = pick(run); map.set(key, { label: label(run), count: (map.get(key)?.count ?? 0) + 1 }); } return [...map.entries()].map(([value, item]) => ({ value, label: item.label, count: item.count })).sort((a, b) => a.label.localeCompare(b.label)); };
  const scenarioOptions = useMemo(() => facet((run) => run.scenario, (run) => (run.scenarioTitle !== run.scenario ? run.scenarioTitle : run.scenario)), [sourceRuns]);
  const modelOptions = useMemo(() => facet((run) => run.model, (run) => run.model), [sourceRuns]);
  const kindOptions = useMemo(() => facet((run) => run.runProfile ?? "benchmark", (run) => (run.runProfile === "assessment" ? t("평가 Run") : t("벤치마크 Run"))), [sourceRuns]);
  const byId = useMemo(() => new Map(layers.map((layer) => [layer.id, layer])), [layers]);
  const DEFAULT_LAYER = "__default";
  const [layerChoice, setLayerChoice] = useState(initialRunId ? `run:${initialRunId}` : DEFAULT_LAYER);
  const [runTabId, setRunTabId] = useState<string | undefined>(initialRunId ? `run:${initialRunId}` : undefined);
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<string | undefined>(initialTechnique);
  const [exportOpen, setExportOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const [expandAll, setExpandAll] = useState(false);
  // Only the techniques the layer touches are shown unless the reader asks for all, and only when it touches some.
  const [hideChoice, setHideChoice] = useState<boolean | null>(null);
  const [refresh, setRefresh] = useState(0);
  const frame = useRef<HTMLDivElement>(null);
  const [full, setFull] = useState(false);
  useEffect(() => { const sync = () => setFull(document.fullscreenElement === frame.current); document.addEventListener("fullscreenchange", sync); return () => document.removeEventListener("fullscreenchange", sync); }, []);
  const toggleFull = () => { if (document.fullscreenElement) void document.exitFullscreen(); else void frame.current?.requestFullscreen?.(); };

  // Opened on the first layer that colours a technique, so the first screen is not a white matrix.
  const firstWithCells = layers.find((item) => item.group !== "Run 흐름" && item.cells.size > 0)?.id ?? layers[0].id;
  const layerId = layerChoice === DEFAULT_LAYER ? firstWithCells : layerChoice;
  const baseLayer = byId.get(layerId) ?? layers[0];
  // A technique used by fewer Runs than the filter asks for is left out.
  const layer = useMemo<Layer>(() => (minRuns > 1 && baseLayer.group !== "Run 흐름" ? { ...baseLayer, cells: new Map([...baseLayer.cells].filter(([, cell]) => (cell.runIds?.length ?? 0) >= minRuns)) } : baseLayer), [baseLayer, minRuns]);
  const hideUnscored = hideChoice ?? true;
  const setHideUnscored = (update: (value: boolean) => boolean) => setHideChoice(update(hideUnscored));
  const layerRun = layer.group === "Run 흐름" ? sourceRuns.find((run) => `run:${run.runId}` === layer.id) : undefined;
  const runsById = useMemo(() => new Map(sourceRuns.map((run) => [run.runId, run])), [sourceRuns]);

  // The matrix: one call for every Run's tagged actions, in the console's time range and data scope. It asks again when a
  // Run appears or finishes (the signature) and when the range or scope changes; an answer that arrives late is dropped.
  const runsSignature = useMemo(() => baseRuns.map((run) => `${run.runId}:${run.finishedAt ?? ""}`).join("|"), [baseRuns]);
  const hasActiveRuns = baseRuns.some((run) => isActiveRunStatus(run.status));
  useEffect(() => {
    if (!historyLoaded) return;
    let stale = false;
    const load = () => api.getEvents({ runs: 200, limit: 5000, tagged_only: true, ...rangeQuery(timeRange) })
      .then((body: { truncated: boolean; events: Array<ActionTag & { run_id: string }> }) => {
        if (stale) return;
        const grouped = new Map<string, ActionTag[]>();
        for (const row of body.events) grouped.set(row.run_id, [...(grouped.get(row.run_id) ?? []), row]);
        setTaggedByRun(grouped);
        setTaggedTruncated(body.truncated);
        setTaggedError(false);
      })
      .catch(() => { if (!stale) { setTaggedByRun(new Map()); setTaggedError(true); } });
    load();
    const timer = hasActiveRuns ? window.setInterval(load, 2000) : undefined;
    return () => { stale = true; if (timer !== undefined) window.clearInterval(timer); };
  }, [historyLoaded, runsSignature, timeRange, refresh, hasActiveRuns]);
  const json = useMemo(() => JSON.stringify(toNavigatorLayer(layer), null, 2), [layer]);
  const experimentLayers = useMemo(() => layers.filter((item) => item.id === "attack-success" || item.id === "prevention" || item.group === "모델별"), [layers]);
  const runLayers = useMemo(() => layers.filter((item) => item.group === "Run 흐름"), [layers]);
  const runTab = runTabId ? byId.get(runTabId) : undefined;
  const pickLayer = (id: string) => { setLayerChoice(id); setSelected(undefined); };
  // A chosen Run stays selected in its picker while other layers are viewed; only ✕ clears it.
  const openRunTab = (id: string) => { if (!id) return; setRunTabId(id); pickLayer(id); };
  const closeRunTab = () => { if (layerId === runTabId) pickLayer(DEFAULT_LAYER); setRunTabId(undefined); };

  const copyJson = async () => {
    try { await navigator.clipboard?.writeText(json); setCopied(true); setTimeout(() => setCopied(false), 1500); } catch { /* clipboard may be blocked */ }
  };
  const downloadCsv = () => {
    const url = URL.createObjectURL(new Blob([layerCsv(layer)], { type: "text/csv;charset=utf-8" }));
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `${layer.id.replace(/[:/]/g, "_")}.csv`;
    anchor.click();
    URL.revokeObjectURL(url);
  };
  const downloadJson = () => {
    const url = URL.createObjectURL(new Blob([json], { type: "application/json" }));
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `${layer.id.replace(/[:/]/g, "_")}.json`;
    anchor.click();
    URL.revokeObjectURL(url);
  };

  // ── Run selector sidebar data ────────────────────────────────────────────────
  const summary = useMemo(() => summarizeRuns(scopedRuns), [scopedRuns]);
  const activeRunId = runTabId?.replace(/^run:/, "");
  const runOptions = useMemo(() => sourceRuns.slice().sort((a, b) => (b.startedAt ?? "").localeCompare(a.startedAt ?? "")).map((run) => ({
    id: run.runId,
    label: `${run.scenarioTitle !== run.scenario ? run.scenarioTitle : run.scenario} · ${run.model}${run.startedAt ? ` · ${run.startedAt.slice(5, 16).replace("T", " ")}` : ""}`,
  })), [sourceRuns]);

  return (
    <main ref={frame} className={cn("flex-1 overflow-y-auto", full && "bg-background")} aria-label={t("ATT&CK")}>
      <div className={cn(PAGE_BODY, "gap-4")}>
        {taggedTruncated && <p role="status" className="m-0 rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-xs">{t("기법 태그가 달린 행동이 너무 많아 일부 Run이 집계에서 빠졌을 수 있습니다. 시간 범위를 좁혀 보세요.")}</p>}


        {/* 2-column layout: Run selector on left, matrix on right */}
        <div className="grid gap-4">

          {/* ── Right: toolbar + matrix ──────────────────────────────────── */}
          <div className="flex flex-col gap-4 min-w-0">

        <div data-attack-toolbar className="flex min-w-0 flex-col gap-3 border-b border-border pb-4">
        <div className="flex min-w-0 flex-col gap-3 xl:flex-row xl:items-center">
          <div className="grid min-w-0 flex-1 gap-2 sm:grid-cols-[minmax(180px,1.2fr)_minmax(144px,.8fr)_minmax(180px,1fr)]">
          <KitSelect inline filter value={activeRunId ?? ""} onChange={(_event: unknown, change: { value?: string | number | boolean }) => { const next = String(change.value ?? ""); if (!next) { closeRunTab(); pickLayer(DEFAULT_LAYER); } else openRunTab(`run:${next}`); }} className="h-9" aria-label={t("Run 선택")}>
            <KitSelect.Option value="" label={`${t("전체 집계")} (${summary.runs}${t("개")})`} />
            {runOptions.map((option) => <KitSelect.Option key={option.id} value={option.id} label={option.label} />)}
          </KitSelect>
          <KitSelect inline placeholder={t("Run 흐름 보는 중")} value={layer.group === "Run 흐름" ? "" : layer.id} onChange={(_event: unknown, change: { value?: string | number | boolean }) => { const next = String(change.value ?? ""); if (next) pickLayer(next); }} className="h-9" aria-label={t("집계 지표")}>
            <KitSelect.Option value="observed" label={t("관측된 기법")} />
            {experimentLayers.map((item) => <KitSelect.Option key={item.id} value={item.id} label={item.id === "prevention" ? t("차단률") : `${t("도달률")} · ${item.id === "attack-success" ? t("전체") : item.name}`} />)}
          </KitSelect>
          <KitSearch inline value={query} onChange={(_event: unknown, change: { value: string }) => setQuery(change.value)} placeholder={t("기법 ID 또는 이름")} aria-label={t("기법 검색")} className="min-w-0 [&_input]:h-9" />
          </div>
          <div className="flex shrink-0 items-center gap-3 xl:ml-auto">
            <Segmented size="md" className="h-9 [&>button]:h-8" label={t("보기 방식")} value={mode} onChange={setMode} options={[{ value: "matrix", label: t("매트릭스") }, { value: "table", label: t("표") }]} />
            <div className="flex items-center gap-1 border-l border-border pl-3">
              <Button type="button" variant="ghost" size="icon" className="size-9" aria-label={full ? t("전체 화면 닫기") : t("전체 화면")} title={full ? t("전체 화면 닫기") : t("전체 화면")} onClick={toggleFull}>{full ? <Minimize2 /> : <Maximize2 />}</Button>
              <Button type="button" variant="ghost" size="icon" className="size-9" aria-label={t("새로 고침")} title={t("새로 고침")} onClick={() => setRefresh((value) => value + 1)}><RefreshCw /></Button>
              <Button type="button" variant="ghost" size="icon" className="size-9" aria-label={t("레이어 내보내기")} title={t("레이어 내보내기")} onClick={() => setExportOpen(true)}><Download /></Button>
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3">
        {!layerRun && layer.group !== "Run 흐름" && (
          <div className="grid w-full grid-cols-2 gap-2 sm:flex sm:w-auto sm:flex-wrap [&>button]:!h-9 [&>button]:!w-full sm:[&>button]:!w-40">
            <FacetSelect label={t("시나리오")} options={scenarioOptions} selected={scenarioSet} onChange={setScenarioSet} />
            <FacetSelect label={t("모델")} options={modelOptions} selected={modelSet} onChange={setModelSet} />
            <FacetSelect label={t("Run 종류")} options={kindOptions} selected={kindSet} onChange={setKindSet} />
            <KitSelect inline value={String(minRuns)} onChange={(_event: unknown, change: { value?: string | number | boolean }) => setMinRuns(Number(change.value ?? 1))} aria-label={t("사용한 Run 수")}>
              <KitSelect.Option value="1" label={t("사용 횟수 전체")} />
              {[2, 3, 5, 10].map((n) => <KitSelect.Option key={n} value={String(n)} label={t("Run {n}개 이상", { n })} />)}
            </KitSelect>
          </div>
        )}
          {!layerRun && layer.group !== "Run 흐름" && (scenarioSet.size > 0 || modelSet.size > 0 || kindSet.size > 0 || minRuns > 1) && <Button type="button" variant="ghost" className="h-9 px-2 text-xs" onClick={() => { setScenarioSet(new Set()); setModelSet(new Set()); setKindSet(new Set()); setMinRuns(1); }}>{t("필터 해제")}</Button>}
          <KitCheckbox checked={hideUnscored} onChange={(_event, change) => setHideUnscored(() => change.checked)} className="h-9 shrink-0 sm:ml-auto">{t("사용된 기법만")}</KitCheckbox>
        </div>
        </div>

        {taggedByRun !== null && layer.cells.size > 0 && (
          <div className="flex flex-wrap items-end justify-between gap-3">
            <Legend layer={layer} />
            <div className="flex items-center gap-3">
              {layerRun && <Hint label={t("러너가 액션에 남긴 실제 기법 태그입니다.")}><span className="inline-flex items-center gap-1.5 text-xs text-muted-foreground"><Tag className="size-3.5" />{t("실제 태그")}</span></Hint>}
              <button type="button" aria-pressed={expandAll} onClick={() => setExpandAll((value) => !value)} className="border-0 bg-transparent p-0 text-xs text-primary shadow-none hover:underline">{expandAll ? t("하위 기법 접기") : t("하위 기법 모두 펼치기")}</button>
            </div>
          </div>
        )}

        {taggedByRun === null ? (
          <div role="status" className="rounded-lg border border-dashed border-border px-6 py-14 text-center text-sm text-muted-foreground">{t("기법 태그를 불러오는 중")}</div>
        ) : taggedError ? (
          <div role="alert" className="rounded-lg border border-dashed border-destructive/40 bg-destructive/5 px-6 py-14 text-center text-sm text-muted-foreground">
            <p className="m-0">{t("기법 태그를 불러오지 못했습니다. 서버 연결을 확인한 뒤 다시 시도하세요.")}</p>
            <Button type="button" variant="secondary" size="sm" className="mt-3" onClick={() => setRefresh((value) => value + 1)}>{t("다시 시도")}</Button>
          </div>
        ) : (
          <div className="flex flex-col gap-3">
            {false && layer.cells.size === 0 && layer.id === "observed" && (
              <p className="m-0 text-xs text-muted-foreground">
                {t("관측된 기법은 평가 Run에서만 집계됩니다")}
                {experimentLayers.some((item) => item.cells.size > 0) && <Button type="button" variant="ghost" size="sm" className="ml-2 h-auto px-1.5 py-0.5 text-xs" onClick={() => pickLayer("attack-success")}>{t("도달률 보기")}</Button>}
              </p>
            )}
            {mode === "table" ? <TechniqueTable layer={layer} query={query} selectedId={selected} onSelect={setSelected} /> : <AttackMatrix layer={layer} query={query} selectedId={selected} expandAll={expandAll} hideUnscored={hideUnscored} onSelect={setSelected} runsById={runsById} />}
          </div>
        )}

          </div>{/* end right column */}
        </div>{/* end 2-col grid */}
      </div>

      {selected && <TechniqueSheet layer={layer} techniqueId={selected} runs={sourceRuns} onClose={() => setSelected(undefined)} onOpenRun={onOpenRun} />}

      <Sheet open={exportOpen} onClose={() => setExportOpen(false)} title={t("Navigator 레이어 JSON")} description={layer.name} className="max-w-2xl" bodyClassName="flex flex-col gap-3 p-5">
        <div className="flex gap-2">
          <Button variant="outline" size="sm" onClick={copyJson}>{copied ? <Check /> : <Copy />}{copied ? t("복사됨") : t("복사")}</Button>
          <Button variant="outline" size="sm" onClick={downloadJson}><Download />{t("JSON 다운로드")}</Button>
          <Button variant="outline" size="sm" onClick={downloadCsv}><Download />{t("CSV 다운로드")}</Button>
        </div>
        <p className="m-0 text-xs text-muted-foreground">{t("ATT&CK Navigator 레이어 포맷 4.5 · attack.mitre.org의 Navigator에서 ‘Open Existing Layer → Upload’로 열 수 있습니다.")}</p>
        <pre className="m-0 flex-1 overflow-auto rounded-md border border-border bg-secondary/40 p-3 font-mono text-xs leading-relaxed">{json}</pre>
      </Sheet>
    </main>
  );
}
