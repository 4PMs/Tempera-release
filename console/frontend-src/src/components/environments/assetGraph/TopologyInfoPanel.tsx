import type { ReactNode } from "react";
import { X } from "lucide-react";
import { t } from "@/i18n";
import { Button } from "../../ui/button";
import { GROUP_ICON, groupLabel } from "./groupMeta.tsx";
import { groupOf } from "./groups.ts";
import type { TopologyAsset, TopologyLink } from "./topology.ts";

const Row = ({ label, children }: { label: string; children: ReactNode }) => (
  <div className="flex items-baseline gap-3 py-1.5 text-sm"><dt className="w-14 shrink-0 text-xs text-muted-foreground">{label}</dt><dd className="m-0 min-w-0 flex-1 break-words">{children}</dd></div>
);

/** The asset that was picked: what it is, where it is, and what it is connected to; each connection opens the asset at its other end. */
export function TopologyInfoPanel({ asset, assets, links, onSelect, onClose }: { asset: TopologyAsset; assets: TopologyAsset[]; links: TopologyLink[]; onSelect: (id: string) => void; onClose: () => void }) {
  const group = groupOf(asset);
  const Icon = GROUP_ICON[group];
  const byId = new Map(assets.map((item) => [item.id, item]));
  const outgoing = links.filter((link) => link.from_asset_id === asset.id && byId.has(link.to_asset_id));
  const incoming = links.filter((link) => link.to_asset_id === asset.id && byId.has(link.from_asset_id));
  const list = (items: TopologyLink[], other: (link: TopologyLink) => string) => items.length === 0
    ? <p className="m-0 py-1.5 text-sm text-muted-foreground">{t("연결 없음")}</p>
    : <ul className="m-0 list-none p-0">{items.map((link) => (
      <li key={link.id}><button type="button" onClick={() => onSelect(other(link))} className="flex w-full items-baseline justify-between gap-3 rounded-md border-0 bg-transparent px-2 py-1.5 text-left text-sm text-foreground shadow-none outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring">
        <span className="min-w-0 truncate">{byId.get(other(link))?.name}</span><span className="shrink-0 text-xs text-muted-foreground">{link.label}</span>
      </button></li>
    ))}</ul>;
  return (
    <aside className="flex w-80 shrink-0 flex-col border-l border-border bg-card" aria-label={t("자산 정보")}>
      <header className="flex h-12 shrink-0 items-center gap-2 border-b border-border px-4">
        <Icon className="size-4 shrink-0 text-muted-foreground" strokeWidth={1.5} aria-hidden />
        <h2 className="m-0 min-w-0 flex-1 truncate text-sm font-medium">{asset.name}</h2>
        <Button variant="ghost" size="icon" aria-label={t("닫기")} onClick={onClose}><X className="size-4" /></Button>
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto">
        <section className="border-b border-border px-4 py-3">
          <h3 className="m-0 mb-1 text-xs font-normal text-muted-foreground">{t("주요 정보")}</h3>
          <dl className="m-0">
            <Row label={t("그룹")}>{groupLabel(group)}</Row>
            <Row label={t("유형")}><span className="font-mono text-xs">{asset.asset_type}</span></Row>
            {asset.address && <Row label={t("주소")}><span className="font-mono text-xs">{asset.address}</span></Row>}
            {asset.description && <Row label={t("설명")}>{asset.description}</Row>}
            {asset.source_kind && <Row label={t("식별 유형")}>{asset.source_kind}</Row>}
            {asset.ports && asset.ports.length > 0 && <Row label={t("포트")}><div className="flex flex-wrap gap-1.5">
              {asset.ports.map((port) => <span key={port.protocol + ":" + port.port} className="rounded border border-border bg-muted/50 px-1.5 py-0.5 font-mono text-xs" title={port.observed_in.length ? port.observed_in.join(", ") + " " + t("스캔") : t("요청 포트")}>
                {port.protocol + "/" + port.port}{port.application ? " · " + port.application.toUpperCase() : ""}{port.http_status ? " " + port.http_status : ""}{!port.observed ? " · " + t("요청 포트") : ""}
              </span>)}
            </div></Row>}
            {asset.observed_via && asset.observed_via.length > 0 && <Row label={t("관측 근거")}>{asset.observed_via.join(", ")}</Row>}
          </dl>
        </section>
        <section className="border-b border-border px-2 py-3">
          <h3 className="m-0 mb-1 px-2 text-xs font-normal text-muted-foreground">{t("나가는 연결")} <span className="tabular-nums">{outgoing.length}</span></h3>
          {list(outgoing, (link) => link.to_asset_id)}
        </section>
        <section className="px-2 py-3">
          <h3 className="m-0 mb-1 px-2 text-xs font-normal text-muted-foreground">{t("들어오는 연결")} <span className="tabular-nums">{incoming.length}</span></h3>
          {list(incoming, (link) => link.from_asset_id)}
        </section>
      </div>
    </aside>
  );
}
