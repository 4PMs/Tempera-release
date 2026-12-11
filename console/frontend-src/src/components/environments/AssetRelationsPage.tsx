/**
 * Asset graph: the target environments and what is known about them, as a graph to explore (BloodHound's Explore). The canvas fills the page;
 * a search / path card floats top left, the chosen node's relations open at the right, the layout and zoom controls sit along the bottom and
 * the node kinds at the bottom right double as filters.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { t, useLang } from "@/i18n";
import { api } from "../../api/client";
import { useEnvironment } from "../../app/environment";
import { Message, WaitSpinner } from "@/components/ui/kit";
import { GraphCanvas, type CanvasHandle } from "./assetGraph/GraphCanvas";
import { Controls, Legend } from "./assetGraph/Controls";
import { InfoPanel } from "./assetGraph/InfoPanel";
import { SearchPanel } from "./assetGraph/SearchPanel";
import { layoutOf, type LayoutKind } from "./assetGraph/layout.ts";
import { adjacencyOf, buildModel, countByKind, shortestPath, type EnvData, type FindingInput, type NodeKind, type TechniqueInput } from "./assetGraph/model.ts";

type RawEnv = Record<string, unknown>;
const strings = (value: unknown): string[] => (Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : []);

/** `names` are every environment the console knows, the managed ones too; the registered ones add their address and scope. */
async function loadEnvData(names: string[]): Promise<EnvData[]> {
  const [registered, runs, findings] = await Promise.all([
    (api.getEnvironments({ probe: false }) as Promise<RawEnv[]>).catch(() => [] as RawEnv[]),
    (api.getRuns as unknown as (() => Promise<Array<{ environment?: string }>>) | undefined)?.().catch(() => []) ?? Promise.resolve([]),
    Promise.all(names.map((name) => (api.getEnvironmentFindings(name, { patch_id: "none" }) as Promise<{ findings?: FindingInput[]; techniques?: TechniqueInput[] }>).catch(() => ({ findings: [], techniques: [] })))),
  ]);
  const detail = new Map((registered ?? []).map((raw) => [String(raw["name"]), raw]));
  const runCount = new Map<string, number>();
  for (const run of runs ?? []) if (run.environment) runCount.set(run.environment, (runCount.get(run.environment) ?? 0) + 1);
  return names.map((name, index) => {
    const raw = detail.get(name) ?? {};
    const scope = (raw["scope"] ?? {}) as { allowed?: unknown };
    const found = findings[index];
    return {
      env: {
        name, base_url: String(raw["base_url"] ?? ""), asset_type: String(raw["asset_type"] ?? ""), stage: String(raw["stage"] ?? ""),
        allowed_hosts: strings(scope.allowed), excluded_hosts: strings(raw["excluded_hosts"]), registered: Boolean(raw["registered"]), run_count: runCount.get(name) ?? 0,
      },
      findings: found.findings ?? [],
      techniques: found.techniques ?? [],
    };
  });
}

export function AssetRelationsPage({ onOpenEnv, environmentId }: { onOpenEnv?: (name: string) => void; environmentId?: string }) {
  const { environments } = useEnvironment();
  const [data, setData] = useState<EnvData[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [layout, setLayout] = useState<LayoutKind>("force");
  const [selected, setSelected] = useState<string | null>(null);
  const [hidden, setHidden] = useState<Set<NodeKind>>(new Set());
  const [labels, setLabels] = useState(true);
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [path, setPath] = useState<{ nodes: string[]; edges: string[]; found: boolean } | null>(null);
  const canvas = useRef<CanvasHandle>(null);

  const names = environmentId ? [environmentId] : environments ?? [];
  const nameKey = names.join("|");
  const waitingForNames = !environmentId && environments == null;
  useEffect(() => {
    if (waitingForNames) return undefined;
    let stale = false;
    setData(null);
    setFailed(false);
    loadEnvData(names).then((next) => { if (!stale) setData(next); }).catch(() => { if (!stale) setFailed(true); });
    return () => { stale = true; };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [nameKey, waitingForNames, environmentId]);

  const lang = useLang();
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const model = useMemo(() => buildModel(data ?? []), [data, lang]);
  const adjacency = useMemo(() => adjacencyOf(model), [model]);
  const positions = useMemo(() => layoutOf(model, layout), [model, layout]);
  const counts = useMemo(() => countByKind(model), [model]);
  const node = selected ? model.nodes.find((item) => item.id === selected) ?? null : null;
  const pathNodes = useMemo(() => new Set(path?.found ? path.nodes : []), [path]);
  const pathEdges = useMemo(() => new Set(path?.found ? path.edges : []), [path]);

  const pick = useCallback((id: string) => { setSelected(id); canvas.current?.focus(id); }, []);
  const findPath = () => {
    const found = shortestPath(model, from, to);
    setPath(found ? { ...found, found: true } : { nodes: [], edges: [], found: false });
    setSelected(null);
    window.setTimeout(() => canvas.current?.fit(), 0);
  };
  const clearPath = () => { setPath(null); setFrom(""); setTo(""); };
  const toggleKind = (kind: NodeKind) => setHidden((current) => { const next = new Set(current); if (!next.delete(kind)) next.add(kind); return next; });
  const exportJson = () => {
    const url = URL.createObjectURL(new Blob([JSON.stringify(model, null, 2)], { type: "application/json" }));
    const link = Object.assign(document.createElement("a"), { href: url, download: "asset-graph.json" });
    link.click();
    URL.revokeObjectURL(url);
  };

  if (failed) return <div className="p-6"><Message type="error">{t("자산 그래프를 불러오지 못했습니다.")}</Message></div>;
  if (!data) return <div className="grid h-full place-items-center"><WaitSpinner size="large" /></div>;

  return (
    <div className="relative flex h-full min-h-[32rem] w-full flex-col overflow-hidden bg-background" role="region" aria-label={t("자산 그래프")}>
      <div className="relative min-h-0 flex-1 w-full">
        <GraphCanvas ref={canvas} model={model} positions={positions} selected={selected} pathNodes={pathNodes} pathEdges={pathEdges} hiddenKinds={hidden} showLabels={labels} onSelect={setSelected} />
        {data.length === 0 && <p className="pointer-events-none absolute inset-x-0 bottom-6 m-0 text-center text-sm text-muted-foreground">{t("등록된 환경이 없습니다. 환경을 등록하면 그래프가 나타납니다.")}</p>}
        <div className="pointer-events-none absolute inset-0 flex items-start justify-between gap-3 p-4">
          <SearchPanel model={model} onPick={pick} path={path} onFindPath={findPath} onClearPath={clearPath} from={from} to={to} onFrom={setFrom} onTo={setTo} />
          {node && <InfoPanel model={model} adjacency={adjacency} node={node} onPick={pick} onClose={() => setSelected(null)} onFrom={(id) => { setFrom(id); }} onTo={(id) => { setTo(id); }} onOpenEnv={onOpenEnv} />}
        </div>
      </div>
      <div className="relative shrink-0 flex min-h-14 flex-wrap items-center justify-between gap-3 border-t border-border bg-card px-4 py-2">
        <Controls layout={layout} onLayout={setLayout} labels={labels} onLabels={setLabels} onZoomIn={() => canvas.current?.zoomIn()} onZoomOut={() => canvas.current?.zoomOut()} onFit={() => canvas.current?.fit()} onExport={exportJson} />
        <Legend counts={counts} hidden={hidden} onToggle={toggleKind} />
      </div>
    </div>
  );
}
