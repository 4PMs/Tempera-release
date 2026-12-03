/**
 * 그래프 — the entity/relation ontology of an environment's Run memory (findings, scenarios, CWEs, ATT&CK techniques), or how alike its indexed
 * Runs are. Laid out as LightRAG's graph viewer is: the graph fills the page, a search card floats at the top left, the selected entity's
 * properties open at the right, and the layout, labels and legend sit along the bottom.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { api, type MemoryEnvStat } from "@/api/client";
import { Message, WaitSpinner } from "@/components/ui/kit";
import { Minus, Plus } from "@/components/ui/icons";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/input";
import { Switch } from "@/components/ui/shadcn/switch";
import { GraphCanvas, type CanvasHandle } from "./ontology/GraphCanvas";
import { layoutOf, type LayoutKind } from "./ontology/layout.ts";
import { adjacencyOf, countByType, fromOntology, fromSimilarity, fromSimilarityByScenario, typesOf, type OntoModel } from "./ontology/model.ts";
import { PropertiesPanel } from "./ontology/PropertiesPanel";
import { SearchCard } from "./ontology/SearchCard";
import { iconPath, typeLabel } from "./ontology/style.ts";

type Source = "ontology" | "similarity";
const EMPTY: OntoModel = { nodes: [], edges: [] };
const THRESHOLDS = ["0.2", "0.35", "0.5", "0.7"];
const select = (set: (value: string) => void) => (event: { target: { value: string } }) => set(event.target.value);

/** A switch with its label, the one toggle of every control row. */
const Toggle = ({ checked, onChange, children }: { checked: boolean; onChange: (on: boolean) => void; children: string }) => (
  <label className="flex items-center gap-2 text-sm text-muted-foreground"><Switch checked={checked} onCheckedChange={onChange} aria-label={children} />{children}</label>
);

export function MemoryGraphPage({ envs }: { envs: MemoryEnvStat[] }) {
  const names = useMemo(() => envs.map((env) => env.environment), [envs]);
  const [environment, setEnvironment] = useState(names[0] ?? "");
  const [source, setSource] = useState<Source>("ontology");
  const [threshold, setThreshold] = useState("0.35");
  const [withDisabled, setWithDisabled] = useState(true);
  const [byScenario, setByScenario] = useState(true);
  const [model, setModel] = useState<OntoModel>(EMPTY);
  const [schemaOrder, setSchemaOrder] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [layout, setLayout] = useState<LayoutKind>("atlas");
  const [selected, setSelected] = useState<string | null>(null);
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [labels, setLabels] = useState(true);
  const [edgeLabels, setEdgeLabels] = useState(false);
  const [nonce, setNonce] = useState(0);
  const canvas = useRef<CanvasHandle>(null);

  useEffect(() => { if (!names.includes(environment)) setEnvironment(names[0] ?? ""); }, [names, environment]);

  useEffect(() => {
    if (!environment) { setModel(EMPTY); return undefined; }
    let cancelled = false;
    setLoading(true); setError(""); setSelected(null);
    const request = source === "ontology"
      ? api.getMemoryOntology(environment, 2000, withDisabled).then((graph) => ({ next: fromOntology(graph), order: graph.schema.entity_types }))
      : api.getMemoryGraph(environment, Number(threshold)).then((graph) => (byScenario ? { next: fromSimilarityByScenario(graph), order: ["Scenario"] } : { next: fromSimilarity(graph), order: ["Run"] }));
    request
      .then(({ next, order }) => { if (!cancelled) { setModel(next); setSchemaOrder(order); setHidden(new Set()); } })
      .catch((failure) => { if (!cancelled) { setModel(EMPTY); setError(failure instanceof Error ? failure.message : "그래프를 불러오지 못했습니다."); } })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [environment, source, threshold, withDisabled, byScenario, nonce]);

  const adjacency = useMemo(() => adjacencyOf(model), [model]);
  const types = useMemo(() => typesOf(model, schemaOrder), [model, schemaOrder]);
  const counts = useMemo(() => countByType(model), [model]);
  const positions = useMemo(() => layoutOf(model, layout, schemaOrder), [model, layout, schemaOrder]);
  const current = selected ? model.nodes.find((node) => node.id === selected) ?? null : null;

  const pick = (id: string | null) => { setSelected(id); if (id) window.setTimeout(() => canvas.current?.focus(id), 0); };
  const toggleType = (type: string) => setHidden((prev) => { const next = new Set(prev); if (next.has(type)) next.delete(type); else next.add(type); return next; });
  const exportJson = () => {
    const url = URL.createObjectURL(new Blob([JSON.stringify(model, null, 2)], { type: "application/json" }));
    const link = document.createElement("a");
    link.href = url; link.download = `memory-${source}-${environment}.json`; link.click();
    URL.revokeObjectURL(url);
  };

  if (names.length === 0) return <div className="flex h-full items-center justify-center"><Message type="info">인덱싱된 환경이 없습니다.</Message></div>;

  return (
    <div className="flex h-full min-h-0 w-full flex-col">
      <div className="flex min-h-12 flex-wrap items-center gap-2 border-b border-border bg-background px-4 py-2">
        {names.length > 1 && (
          <Select value={environment} onChange={select(setEnvironment)} className="w-44" aria-label="환경">
            {names.map((name) => <option key={name} value={name}>{name}</option>)}
          </Select>
        )}
        <Select value={source} onChange={select((value) => setSource(value as Source))} className="w-40" aria-label="보기">
          <option value="ontology">온톨로지</option>
          <option value="similarity">Run 유사도</option>
        </Select>
        {source === "similarity" && (
          <Select value={threshold} onChange={select(setThreshold)} className="w-44" aria-label="유사도 기준">
            {THRESHOLDS.map((value) => <option key={value} value={value}>{`유사도 ${Math.round(Number(value) * 100)}% 이상`}</option>)}
          </Select>
        )}
        {source === "similarity" && <Toggle checked={byScenario} onChange={setByScenario}>시나리오별 묶기</Toggle>}
        {source === "ontology" && <Toggle checked={withDisabled} onChange={setWithDisabled}>제외된 청크 포함</Toggle>}
        <span className="ml-auto font-mono text-xs tabular-nums text-muted-foreground">엔티티 {model.nodes.length} · 관계 {model.edges.length}</span>
        <Button variant="outline" disabled={loading} onClick={() => setNonce((n) => n + 1)}>새로 고침</Button>
      </div>

      <div className="relative min-h-0 flex-1 w-full">
        {loading ? <div className="flex h-full items-center justify-center"><WaitSpinner size="large" /></div>
          : error ? <div className="flex h-full items-center justify-center p-6"><Message type="error">{error}</Message></div>
          : model.nodes.length === 0 ? <div className="flex h-full items-center justify-center p-6"><Message type="info">이 환경에는 승인 후 인덱싱한 Run이 없습니다.</Message></div>
          : (
            <>
              <GraphCanvas ref={canvas} model={model} types={types} positions={positions} selected={selected} hiddenTypes={hidden} showLabels={labels} showEdgeLabels={edgeLabels} onSelect={pick} />
              <div className="pointer-events-none absolute inset-0 flex items-start justify-between gap-3 p-3">
                <SearchCard model={model} types={types} onPick={pick} />
                {current && <PropertiesPanel model={model} adjacency={adjacency} types={types} node={current} onPick={pick} onClose={() => setSelected(null)} />}
              </div>
            </>
          )}
      </div>

      <div className="relative shrink-0 flex min-h-14 flex-wrap items-center justify-between gap-x-3 gap-y-2 border-t border-border bg-card px-4 py-2">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
          <Select value={layout} onChange={select((value) => setLayout(value as LayoutKind))} className="w-36" aria-label="레이아웃">
            <option value="atlas">힘 기반 배치</option>
            <option value="concentric">유형별 동심원</option>
            <option value="circle">원형 배치</option>
          </Select>
          <Toggle checked={labels} onChange={setLabels}>라벨</Toggle>
          <Toggle checked={edgeLabels} onChange={setEdgeLabels}>관계 이름</Toggle>
          <span className="mx-1 h-5 w-px bg-border" aria-hidden />
          <div className="flex items-center gap-1">
            <Button variant="outline" size="icon" aria-label="확대" onClick={() => canvas.current?.zoomIn()}><Plus className="size-4" /></Button>
            <Button variant="outline" size="icon" aria-label="축소" onClick={() => canvas.current?.zoomOut()}><Minus className="size-4" /></Button>
            <Button variant="outline" onClick={() => canvas.current?.fit()}>전체 맞춤</Button>
          </div>
          <Button variant="outline" disabled={model.nodes.length === 0} onClick={exportJson}>JSON 내보내기</Button>
        </div>
        <div className="flex flex-wrap items-center gap-1" role="group" aria-label="엔티티 유형">
          {types.map((type) => {
            const off = hidden.has(type);
            return (
              <button key={type} type="button" aria-pressed={!off} onClick={() => toggleType(type)} className="flex h-[30px] items-center gap-1.5 rounded-lg border-0 bg-transparent px-2 text-xs text-foreground shadow-none outline-none transition-colors hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring">
                <svg viewBox="0 0 24 24" className={cn("size-3.5 shrink-0 text-muted-foreground", off && "opacity-40")} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden dangerouslySetInnerHTML={{ __html: iconPath(type) }} />
                <span className={cn(off && "text-muted-foreground line-through")}>{typeLabel(type)}</span>
                <span className="text-xs tabular-nums text-muted-foreground">{counts.get(type) ?? 0}</span>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
}
