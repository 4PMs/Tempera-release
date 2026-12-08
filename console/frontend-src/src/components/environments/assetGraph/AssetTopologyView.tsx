import { useMemo, useState } from "react";
import { Maximize2, Search } from "lucide-react";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { useDark } from "../../../lib/graphCanvas.ts";
import { Button } from "../../ui/button";
import { Input } from "../../ui/input";
import { Segmented } from "../../ui/segmented";
import { TopologyScene, type SceneMode } from "./TopologyScene";
import { TopologyInfoPanel } from "./TopologyInfoPanel";
import { groupLabel, groupTint } from "./groupMeta.tsx";
import { filterTopology, groupAssets, matchesFilter, type GroupId } from "./groups.ts";
import type { TopologyAsset, TopologyLink } from "./topology.ts";

const chip = (active: boolean) => cn("inline-flex h-7 items-center gap-1.5 rounded-md border bg-transparent px-2.5 text-xs shadow-none outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring", active ? "border-foreground/30 bg-accent text-foreground" : "border-border text-muted-foreground hover:bg-accent/50 hover:text-foreground");

/**
 * An environment's assets as the groups they belong to, drawn once and seen flat (2D) or tilted (3D). Search dims what it misses, the group chips keep one group,
 * and an asset can be picked in either view to read what it is and what it is connected to.
 */
export function AssetTopologyView({ assets, links }: { assets: TopologyAsset[]; links: TopologyLink[] }) {
  const dark = useDark();
  const [mode, setMode] = useState<SceneMode>("2d");
  const [group, setGroup] = useState<GroupId | "">("");
  const [query, setQuery] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [fitSignal, setFitSignal] = useState(0);
  const groups = useMemo(() => groupAssets(assets), [assets]);
  const shown = useMemo(() => filterTopology(assets, links, { group }), [assets, links, group]);
  const matches = useMemo(() => (query.trim() ? new Set(shown.assets.filter((asset) => matchesFilter(asset, { query })).map((asset) => asset.id)) : null), [shown, query]);
  const selected = shown.assets.find((asset) => asset.id === selectedId);

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex min-h-12 shrink-0 flex-wrap items-center gap-2 border-b border-border bg-background px-4 py-2">
        <label className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" strokeWidth={1.5} aria-hidden />
          <Input className="w-64 pl-8" value={query} placeholder={t("자산 이름, 주소 검색")} aria-label={t("자산 이름, 주소 검색")} onChange={(event) => setQuery(event.target.value)} />
        </label>
        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label={t("그룹")}>
          <button type="button" aria-pressed={group === ""} className={chip(group === "")} onClick={() => setGroup("")}>{t("전체")}<span className="tabular-nums">{assets.length}</span></button>
          {groups.map((item) => (
            <button key={item.id} type="button" aria-pressed={group === item.id} className={chip(group === item.id)} onClick={() => setGroup(group === item.id ? "" : item.id)}>
              <i className="size-2.5 rounded-sm border" style={{ background: groupTint(item.id, dark).fill, borderColor: groupTint(item.id, dark).edge }} aria-hidden />{groupLabel(item.id)}<span className="tabular-nums">{item.assets.length}</span>
            </button>
          ))}
        </div>
        <div className="ml-auto flex items-center gap-2">
          <Segmented<SceneMode> size="sm" label={t("보기 방식")} value={mode} onChange={setMode} options={[{ value: "2d", label: "2D" }, { value: "3d", label: "3D" }]} />
          <Button variant="outline" onClick={() => setFitSignal((value) => value + 1)}><Maximize2 className="size-4" strokeWidth={1.5} aria-hidden />{t("전체 보기")}</Button>
        </div>
      </div>
      <div className="flex min-h-0 flex-1">
        <div className="relative min-w-0 flex-1">
          {shown.assets.length === 0
            ? <p className="m-0 grid h-full place-items-center text-sm text-muted-foreground">{t("조건에 맞는 자산이 없습니다")}</p>
            : <TopologyScene assets={shown.assets} links={shown.links} mode={mode} selectedId={selected?.id ?? null} matches={matches} fitSignal={fitSignal} onSelect={setSelectedId} />}
        </div>
        {selected && <TopologyInfoPanel asset={selected} assets={shown.assets} links={shown.links} onSelect={setSelectedId} onClose={() => setSelectedId(null)} />}
      </div>
    </div>
  );
}
