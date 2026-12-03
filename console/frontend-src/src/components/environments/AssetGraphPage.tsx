import { t } from "@/i18n";
import { useEffect, useMemo, useState } from "react";
import { api } from "../../api/client";
import { ALL_ENVIRONMENTS, useEnvironment } from "../../app/environment";
import { Button } from "../ui/button";
import { Segmented } from "../ui/segmented";
import { AssetTopologyView } from "./assetGraph/AssetTopologyView";
import type { TopologyAsset as Asset, TopologyLink as AssetLink } from "./assetGraph/topology";
import { AssetRelationsPage } from "./AssetRelationsPage";

type GraphView = "topology" | "relations";
type Environment ={ name: string; display_name?: string | null; adapter?: string; inventory?: boolean };
type TopologyMeta = { source?: string; reference?: { name?: string; version?: string; runtime_verified?: boolean } };
/** The environment topology uses the same assets and links as scenario authoring. */
export function AssetGraphPage({ onOpenEnv, onOpenBuilder, environmentId }: {
  onOpenEnv?: (name: string) => void;
  onOpenBuilder?: (name: string) => void;
  environmentId?: string;
}) {
  const { environments: evidenceEnvironments, environment: globalEnvironment, requestedEnvironment } = useEnvironment();
  const [registered, setRegistered] = useState<Environment[]>([]);
  const environments = useMemo(() => {
    const items: Environment[] = registered.map((item) => ({ ...item, inventory: item.adapter !== "benchmark-worker" }));
    const known = new Set(items.map((item) => item.name));
    for (const name of evidenceEnvironments ?? []) if (!known.has(name)) items.push({ name, inventory: false });
    return items;
  }, [registered, evidenceEnvironments]);
  const [assets, setAssets] = useState<Asset[]>([]);
  const [links, setLinks] = useState<AssetLink[]>([]);
  const [topologyMeta, setTopologyMeta] = useState<TopologyMeta | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [view, setView] = useState<GraphView>("relations");
  // The environment comes from the sidebar switcher; the topology needs one concrete environment, so "all" falls back to the first registered one.
  const picked = environmentId || globalEnvironment || (evidenceEnvironments == null ? requestedEnvironment : null) || ALL_ENVIRONMENTS;
  const selected = picked === ALL_ENVIRONMENTS ? (environments.find((item) => item.inventory)?.name || environments[0]?.name || "") : picked;

  useEffect(() => {
    if (environments.find((item) => item.name === selected)?.adapter === "benchmark-worker") setView("topology");
  }, [selected, environments]);

  useEffect(() => {
    let live = true;
    api.getEnvironments().then((items: Environment[]) => {
      if (!live) return;
      setRegistered(items);
    }).catch((reason: Error) => {
      if (live) { setError(reason.message || "환경 목록을 불러오지 못함"); setLoading(false); }
    });
    return () => { live = false; };
  }, []);

  useEffect(() => {
    if (!selected) return;
    setAssets([]);
    setLinks([]);
    setTopologyMeta(null);
    setError("");
    let live = true;
    setLoading(true);
    setError("");
    api.getEnvironmentTopology(selected)
      .then((topology: { assets: Asset[]; links: AssetLink[] } & TopologyMeta) => {
        if (live) { setAssets(topology.assets); setLinks(topology.links); setTopologyMeta(topology); if (topology.assets.some((asset) => asset.identity_kind)) setView("topology"); }
      })
      .catch((reason: Error) => { if (live) setError(reason.message || "자산 그래프를 불러오지 못함"); })
      .finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
  }, [selected]);

  const hasInventory = environments.some((item) => item.name === selected && item.inventory);
  const frame = "min-h-[480px] flex-1 overflow-hidden bg-background";

  return <main className="flex min-h-0 w-full flex-1 flex-col !max-w-none !p-0 bg-background" aria-label={t("자산 그래프")}>
    <div className="flex min-h-12 flex-wrap items-center gap-2 border-b border-border bg-background px-4 py-2">
      <Segmented<GraphView> label={t("그래프 보기 방식")} value={view} onChange={setView} options={[{ value: "relations", label: t("취약점 관계") }, { value: "topology", label: t("자산 구성") }]} />
      <div className="ml-auto flex items-center gap-2">
        {hasInventory && onOpenEnv && <Button variant="outline" onClick={() => onOpenEnv(selected)}>{t("환경 상세")}</Button>}
        {hasInventory && onOpenBuilder && <Button onClick={() => onOpenBuilder(selected)}>{t("이 그래프로 시나리오 조립")}</Button>}
      </div>
    </div>
    {view === "topology" && !loading && !error && topologyMeta && (
      <p role="note" className="m-0 border-b border-border bg-muted/30 px-4 py-2 text-xs text-muted-foreground md:px-6">
        {topologyMeta.source === "inventory+recon"
          ? t("recon에서 관측한 IP·URL·기타 식별자와 포트입니다. 노드를 선택하면 관계와 근거를 볼 수 있습니다.")
          : topologyMeta.source === "benchmark_worker"
          ? assets.length
            ? t("worker의 문제 목록에서 확인된 대상입니다. 실행 중에만 생성되며, 확인되지 않은 내부 자산과 연결 관계는 표시하지 않습니다.")
            : t("worker의 문제 목록이 비어 있습니다. 대상이 없는지 fixture 설정을 확인하세요.")
          : topologyMeta.reference?.runtime_verified === false
            ? t("참조 아키텍처입니다. 현재 VM에서 탐색한 자산 목록이 아닙니다.")
            : t("등록 자산과 시나리오 카탈로그에 선언된 대상입니다. 현재 실행 상태는 환경 목록에서 확인하세요.")}
      </p>
    )}
    {error && view === "relations" && <div role="alert" className="flex items-center gap-2 border-b border-border bg-card px-4 py-2 text-sm"><i className="size-1.5 shrink-0 rounded-full bg-destructive" />{error}</div>}
    <div className={`${frame} relative`}>
      <div className={`absolute inset-0 ${view !== "relations" ? "invisible pointer-events-none" : ""}`} aria-hidden={view !== "relations"} inert={view !== "relations"}>
        <AssetRelationsPage key={picked} environmentId={picked === ALL_ENVIRONMENTS ? undefined : picked} onOpenEnv={onOpenEnv} />
      </div>
      <div className={`absolute inset-0 ${view !== "topology" ? "invisible pointer-events-none" : ""}`} aria-hidden={view !== "topology"} inert={view !== "topology"}>
        {loading ? <div className="grid h-full place-items-center text-sm text-muted-foreground">{t("불러오는 중")}</div>
          : error ? <div role="alert" className="grid h-full place-items-center text-sm"><span className="flex items-center gap-2"><i className="size-1.5 shrink-0 rounded-full bg-destructive" />{error}</span></div>
          : !selected ? <div className="grid h-full place-items-center text-sm text-muted-foreground">{t("등록된 환경 없음")}</div>
          : <AssetTopologyView key={selected} assets={assets} links={links} />}
      </div>
    </div>
  </main>;
}
