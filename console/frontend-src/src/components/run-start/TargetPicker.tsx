import { useEffect, useRef, useState } from "react";
import { api } from "@/api/client";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Box, Cloud, Database, Globe, Layers, Network, Server } from "@/components/ui/icons";
import { Button, Modal, Text } from "@/components/ui/kit";
import { ASSET_LABEL } from "../environments/envModel";
import { ENV_DOT } from "./ScenarioTree";
import { assetAddress, matchingAssets, type PickableAsset } from "./targetAddress";
import type { EnvironmentTarget } from "./useRunForm";

const MAX_ENVIRONMENTS = 40;

/** One line icon for what kind of asset it is, so a list of addresses reads as machines, apps and services. */
function AssetIcon({ type }: { type?: string | null }) {
  const kind = (type ?? "").toLowerCase();
  const Icon = /database|sql|redis|mongo/.test(kind) ? Database
    : /network|router|switch|gateway|firewall|proxy/.test(kind) ? Network
    : /docker|container/.test(kind) ? Box
    : /external|cloud/.test(kind) ? Cloud
    : /web|app|browser/.test(kind) ? Globe
    : /api|service/.test(kind) ? Layers
    : Server;
  return <Icon className="size-4 shrink-0 text-muted-foreground" aria-hidden />;
}

/**
 * Choosing the target from what the console already holds instead of typing it: the registered environments, and under each the assets that have an
 * address. An environment gives its own address; an asset gives its address completed with the environment's scheme and port.
 */
export function TargetPicker({ environments, open, onClose, onPick }: { environments: EnvironmentTarget[]; open: boolean; onClose: () => void; onPick: (environment: string, address: string) => void }) {
  const returnFocus = useRef<null>(null);
  const [query, setQuery] = useState("");
  const [assets, setAssets] = useState<Record<string, PickableAsset[]>>({});
  const [loading, setLoading] = useState(false);

  // The assets are read when the list is opened (the environments can be many, and most openings are for one).
  useEffect(() => {
    if (!open) return;
    let current = true;
    setQuery(""); setLoading(true);
    Promise.all(environments.slice(0, MAX_ENVIRONMENTS).map((item) => api.getEnvironmentAssets(item.name).then((rows: PickableAsset[]) => [item.name, Array.isArray(rows) ? rows : []] as const).catch(() => [item.name, [] as PickableAsset[]] as const)))
      .then((entries) => { if (current) setAssets(Object.fromEntries(entries)); })
      .finally(() => { if (current) setLoading(false); });
    return () => { current = false; };
  }, [open, environments]);

  const q = query.trim().toLowerCase();
  const groups = environments.slice(0, MAX_ENVIRONMENTS).map((item) => {
    const own = `${item.display_name} ${item.name} ${item.base_url ?? ""}`.toLowerCase().includes(q);
    const rows = matchingAssets(assets[item.name] ?? [], own ? "" : q);
    return { item, own, rows };
  }).filter((group) => !q || group.own || group.rows.length > 0);

  const pick = (environment: string, address: string) => { onPick(environment, address); onClose(); };

  return (
    <Modal open={open} returnFocus={returnFocus} onRequestClose={onClose} style={{ width: 560 }}>
      <Modal.Header title={t("대상 고르기")} onRequestClose={onClose} />
      <Modal.Body>
        <div className="flex flex-col gap-3">
          <Text value={query} placeholder={t("환경, 자산, 주소 검색")} autoComplete="off" onChange={(_event: unknown, change: { value: string }) => setQuery(change.value)} />
          {groups.length === 0
            ? <p className="m-0 py-6 text-center text-sm text-muted-foreground">{loading ? t("불러오는 중…") : t("검색 결과가 없습니다")}</p>
            : (
              <ul className="m-0 max-h-96 list-none divide-y divide-border overflow-y-auto rounded-lg border border-border p-0">
                {groups.map(({ item, rows }) => (
                  <li key={item.name}>
                    <button type="button" disabled={!item.base_url} onClick={() => item.base_url && pick(item.name, item.base_url)} className="flex w-full items-center gap-2.5 rounded-none border-0 bg-muted/40 px-3 py-2 text-left shadow-none hover:bg-accent disabled:opacity-60">
                      <span className="grid size-4 shrink-0 place-items-center"><i className={cn("size-2 rounded-full", ENV_DOT[item.status ?? "active"])} aria-hidden /></span>
                      <span className="min-w-0 flex-1 truncate text-sm font-medium">{item.display_name || item.name}</span>
                      <code className="max-w-56 shrink-0 truncate text-xs text-muted-foreground">{item.base_url ?? "—"}</code>
                    </button>
                    {rows.map((asset) => {
                      const address = assetAddress(asset.address ?? "", item.base_url);
                      return (
                        <button key={asset.id} type="button" onClick={() => pick(item.name, address)} className="flex w-full items-center gap-2.5 rounded-none border-0 bg-transparent py-2 pl-8 pr-3 text-left shadow-none hover:bg-accent">
                          <AssetIcon type={asset.asset_type} />
                          <span className="min-w-0 flex-1 truncate text-sm">{asset.name}</span>
                          {asset.asset_type && <span className="shrink-0 text-xs text-muted-foreground">{t(ASSET_LABEL[asset.asset_type] ?? asset.asset_type)}</span>}
                          <code className="max-w-56 shrink-0 truncate text-xs text-muted-foreground">{address}</code>
                        </button>
                      );
                    })}
                  </li>
                ))}
              </ul>
            )}
        </div>
      </Modal.Body>
      <Modal.Footer><Button appearance="secondary" label={t("닫기")} onClick={onClose} /></Modal.Footer>
    </Modal>
  );
}
