import type { GraphModel } from "./model.ts";

export type TopologyPort = { protocol: string; port: number; observed: boolean; observed_in: number[]; application?: string; http_status?: number; server?: string; title?: string };
export type TopologyAsset = { id: string; name: string; asset_type: string; address?: string | null; description?: string | null; identity_kind?: "ip" | "url" | "other"; source_kind?: string; observed_via?: string[]; ports?: TopologyPort[]; label_detail?: string; tile?: { x: number; y: number } };
export type TopologyLink = { id: string; from_asset_id: string; to_asset_id: string; label: string };
export type TopologyStep = { id: string; from_asset_id: string; to_asset_id: string; name: string };

export const assetNodeId = (id: string) => `asset:${id}`;

/** The environment map and the scenario route share these exact node IDs. */
export function buildTopologyModel(assets: TopologyAsset[], links: TopologyLink[], steps: TopologyStep[] = []): GraphModel {
  const known = new Set(assets.map((asset) => asset.id));
  return {
    nodes: assets.map((asset) => ({
      id: assetNodeId(asset.id), kind: "host" as const, label: asset.name,
      detail: asset.address || asset.description || undefined,
      props: { asset_id: asset.id, asset_type: asset.asset_type, address: asset.address || null, description: asset.description || null },
    })),
    edges: [
      ...links.filter((link) => known.has(link.from_asset_id) && known.has(link.to_asset_id)).map((link) => ({
        id: `system:${link.id}`, source: assetNodeId(link.from_asset_id), target: assetNodeId(link.to_asset_id),
        relation: "exposes" as const, props: { label: link.label },
      })),
      ...steps.filter((step) => known.has(step.from_asset_id) && known.has(step.to_asset_id)).map((step) => ({
        id: `route:${step.id}`, source: assetNodeId(step.from_asset_id), target: assetNodeId(step.to_asset_id),
        relation: "exposes" as const, props: { label: step.name, route: true },
      })),
    ],
  };
}
