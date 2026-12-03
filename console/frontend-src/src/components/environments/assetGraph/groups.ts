import { deviceOf } from "./isometric.ts";
import type { TopologyAsset, TopologyLink } from "./topology.ts";

/** An environment's assets belong together by what they are: the application a user reaches, the servers behind it, the data it keeps. */
export type GroupId = "ip" | "url" | "identifier" | "web" | "server" | "database" | "files" | "network";
/** The order the groups are laid out in: from what is reached first to what holds the data. */
export const GROUP_ORDER: GroupId[] = ["ip", "url", "identifier", "network", "web", "server", "database", "files"];
export const groupOf = (asset: Pick<TopologyAsset, "asset_type" | "identity_kind">): GroupId => asset.identity_kind === "other" ? "identifier" : asset.identity_kind ?? deviceOf(asset.asset_type);

export type AssetGroup = { id: GroupId; assets: TopologyAsset[] };

/** The groups that have assets, in layout order; inside a group assets keep a stable name order. */
export function groupAssets(assets: TopologyAsset[]): AssetGroup[] {
  return GROUP_ORDER
    .map((id) => ({ id, assets: assets.filter((asset) => groupOf(asset) === id).sort((a, b) => a.name.localeCompare(b.name) || a.id.localeCompare(b.id)) }))
    .filter((group) => group.assets.length > 0);
}

/**
 * The groups in the order they are laid out: the one that most others connect to goes in the middle of the first row, the groups it talks to most beside it,
 * so the lines between plates stay short and mostly stay out of each other's way.
 */
export function orderGroups(groups: AssetGroup[], links: TopologyLink[]): AssetGroup[] {
  if (groups.length < 3) return groups;
  const owner = new Map<string, GroupId>();
  for (const group of groups) for (const asset of group.assets) owner.set(asset.id, group.id);
  const touch = new Map<GroupId, Map<GroupId, number>>(groups.map((group) => [group.id, new Map()]));
  for (const link of links) {
    const from = owner.get(link.from_asset_id);
    const to = owner.get(link.to_asset_id);
    if (!from || !to || from === to) continue;
    touch.get(from)!.set(to, (touch.get(from)!.get(to) ?? 0) + 1);
    touch.get(to)!.set(from, (touch.get(to)!.get(from) ?? 0) + 1);
  }
  const degree = (id: GroupId) => [...touch.get(id)!.values()].reduce((sum, count) => sum + count, 0);
  const rank = (id: GroupId) => GROUP_ORDER.indexOf(id);
  const sorted = [...groups].sort((a, b) => degree(b.id) - degree(a.id) || rank(a.id) - rank(b.id));
  const hub = sorted[0]!;
  const rest = sorted.slice(1).sort((a, b) => (touch.get(hub.id)!.get(b.id) ?? 0) - (touch.get(hub.id)!.get(a.id) ?? 0) || rank(a.id) - rank(b.id));
  return [rest[0]!, hub, ...rest.slice(1)];
}

export type TopologyFilter = { group?: GroupId | ""; query?: string };

/** Whether an asset passes the filter: its group, and the search text against its name, address and description. */
export function matchesFilter(asset: TopologyAsset, filter: TopologyFilter): boolean {
  if (filter.group && groupOf(asset) !== filter.group) return false;
  const needle = (filter.query ?? "").trim().toLowerCase();
  return !needle || [asset.name, asset.address, asset.description, asset.asset_type, asset.source_kind, ...(asset.ports ?? []).map((port) => String(port.port))].some((value) => value?.toLowerCase().includes(needle));
}

/** The assets that pass, and only the links whose two ends both do. */
export function filterTopology(assets: TopologyAsset[], links: TopologyLink[], filter: TopologyFilter): { assets: TopologyAsset[]; links: TopologyLink[] } {
  const kept = assets.filter((asset) => matchesFilter(asset, filter));
  const ids = new Set(kept.map((asset) => asset.id));
  return { assets: kept, links: links.filter((link) => ids.has(link.from_asset_id) && ids.has(link.to_asset_id)) };
}

/** One asset's cell on its plate: an icon above its name. */
export const CARD = { width: 132, height: 92, gap: 8 } as const;
/** `header` is the room above the first row, `footer` the strip under the last row where the plate is named. */
const PLATE = { padding: 20, header: 24, footer: 44, gap: 72, perRow: 3, columns: 3 } as const;

export type PlateLayout = { id: GroupId; x: number; y: number; width: number; height: number; cards: Array<{ id: string; x: number; y: number }> };

/** Each group is a plate; its assets sit in a grid on it, and plates run in rows so the whole stays wide rather than tall. */
export function layoutGroups(groups: AssetGroup[]): PlateLayout[] {
  const sized = groups.map((group) => {
    const columns = Math.min(PLATE.columns, group.assets.length);
    const rows = Math.ceil(group.assets.length / columns);
    return {
      group, columns,
      width: PLATE.padding * 2 + columns * CARD.width + (columns - 1) * CARD.gap,
      height: PLATE.header + rows * CARD.height + (rows - 1) * CARD.gap + PLATE.footer,
    };
  });
  const plates: PlateLayout[] = [];
  let y = 0;
  for (let start = 0; start < sized.length; start += PLATE.perRow) {
    const row = sized.slice(start, start + PLATE.perRow);
    let x = 0;
    for (const item of row) {
      plates.push({
        id: item.group.id, x, y, width: item.width, height: item.height,
        cards: item.group.assets.map((asset, index) => ({ id: asset.id, x: PLATE.padding + (index % item.columns) * (CARD.width + CARD.gap), y: PLATE.header + Math.floor(index / item.columns) * (CARD.height + CARD.gap) })),
      });
      x += item.width + PLATE.gap;
    }
    y += Math.max(...row.map((item) => item.height)) + PLATE.gap;
  }
  return plates;
}
