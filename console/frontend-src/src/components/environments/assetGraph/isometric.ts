import type { InitialData } from "fossflow";
import type { TopologyAsset, TopologyLink } from "./topology.ts";

type Device = "server" | "database" | "network" | "web" | "files";

export function deviceOf(type: string): Device {
  if (/file|folder|directory|upload|log/i.test(type)) return "files";
  if (/database|mysql|postgres|redis|mongo|sql|storage/i.test(type)) return "database";
  if (/network|router|switch|gateway|firewall|proxy/i.test(type)) return "network";
  if (/web|browser|application|frontend|service|api/i.test(type)) return "web";
  return "server";
}

/** The objects are drawn in five hues; one slate hue keeps their light, shade and shape and leaves colour to what carries meaning. */
function slate(hex: string): string {
  const value = parseInt(hex.slice(1), 16);
  const [r, g, b] = [(value >> 16) & 255, (value >> 8) & 255, value & 255].map((channel) => channel / 255);
  const max = Math.max(r!, g!, b!);
  const min = Math.min(r!, g!, b!);
  const lightness = (max + min) / 2;
  // A fixed hue and a low saturation, so the surfaces still read as light, mid and dark steps of one material.
  const saturation = 0.14;
  const chroma = (1 - Math.abs(2 * lightness - 1)) * saturation;
  const hue = 222 / 60;
  const x = chroma * (1 - Math.abs((hue % 2) - 1));
  const [r1, g1, b1] = hue < 4 ? [0, x, chroma] : [x, 0, chroma];
  const m = lightness - chroma / 2;
  return `#${[r1, g1, b1].map((channel) => Math.round((channel + m) * 255).toString(16).padStart(2, "0")).join("")}`;
}

/** Preprojected SVGs stay upright on FossFLOW's isometric plane. */
function deviceIcon(device: Device): string {
  const body = device === "files"
    ? '<path d="M14 34l24-12 12 7 22-4 11 10-39 23-30-17z" fill="#ddd4fc"/><path d="M14 41l30 17v32L14 73z" fill="#a998df"/><path d="M44 58l39-23-7 37-32 18z" fill="#7c67bd"/><path d="M19 45l20 12m10 9 24-14" stroke="#ede9fe" stroke-width="2"/>'
    : device === "database"
    ? '<path d="M22 28v42c0 18 52 18 52 0V28" fill="#6366b8"/><path d="M48 36v49c15 0 26-6 26-15V28" fill="#464887"/><ellipse cx="48" cy="28" rx="26" ry="13" fill="#c7c9ff"/><ellipse cx="48" cy="28" rx="19" ry="8" fill="#9296e8"/><path d="M22 43c0 17 52 17 52 0M22 57c0 17 52 17 52 0" fill="none" stroke="#b8baff" stroke-width="2"/>'
    : device === "network"
      ? '<path d="M12 53l37-20 35 20-37 21z" fill="#c4d9ee"/><path d="M12 53v16l35 20V74z" fill="#7ca4ca"/><path d="M47 74v15l37-20V53z" fill="#527ca6"/><path d="M25 55l12 7m14 8 17-10M43 46l12 7" stroke="#fff" stroke-width="3"/><path d="M56 76v5m7-9v5m7-9v5" stroke="#99f6e4" stroke-width="3"/>'
      : device === "web"
        ? '<path d="M18 24l53-8 9 53-53 11z" fill="#414975"/><path d="M23 29l43-7 7 40-43 9z" fill="#e0edff"/><path d="M23 29l43-7 2 10-43 8z" fill="#9299e7"/><path d="M38 48l-5 6 7 4m15-13 7 4-5 6m-9-11-3 17" fill="none" stroke="#6266b1" stroke-width="2"/><path d="M45 77l2 8-15 5 20 4 15-7-17-3" fill="#9ca9ca"/>'
        : '<path d="M22 25l29-15 24 14-29 16z" fill="#d6d9f2"/><path d="M22 25v47l24 15V40z" fill="#939bc8"/><path d="M46 40v47l29-16V24z" fill="#59628e"/><path d="M51 48l18-10m-18 22 18-10m-18 22 18-10" stroke="#cbd5ff" stroke-width="5"/><path d="M53 49l2-1m-2 13 2-1m-2 13 2-1" stroke="#86efac" stroke-width="3"/>';
  const toned = body.replace(/#[0-9a-fA-F]{6}\b/g, (hex) => (hex.toLowerCase() === "#ffffff" ? hex : slate(hex)));
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="96" height="104" viewBox="0 0 96 104"><ellipse cx="48" cy="90" rx="35" ry="10" fill="#64748b" opacity=".12"/>${toned}</svg>`;
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}

const DEVICES: Device[] = ["server", "database", "network", "web", "files"];
const icons = DEVICES.map((id) => ({ id, name: id, url: deviceIcon(id), isIsometric: true }));
const escapeHtml = (value: string) => value.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");

/** Directed breadth-first layers keep peers together; cycles and isolated assets still receive a unique tile. */
export function isometricModel(assets: TopologyAsset[], links: TopologyLink[]): InitialData {
  const ordered = [...assets].sort((a, b) => a.name.localeCompare(b.name) || a.id.localeCompare(b.id));
  const ids = new Set(ordered.map((asset) => asset.id));
  const edges = links.filter((link) => ids.has(link.from_asset_id) && ids.has(link.to_asset_id) && link.from_asset_id !== link.to_asset_id);
  const incoming = new Set(edges.map((link) => link.to_asset_id));
  const out = new Map<string, string[]>();
  for (const edge of edges) out.set(edge.from_asset_id, [...(out.get(edge.from_asset_id) ?? []), edge.to_asset_id]);
  const depths = new Map<string, number>();
  const visit = (root: string) => {
    const queue = [root];
    depths.set(root, 0);
    for (let i = 0; i < queue.length; i++) {
      const id = queue[i];
      for (const next of out.get(id) ?? []) if (!depths.has(next)) {
        depths.set(next, (depths.get(id) ?? 0) + 1);
        queue.push(next);
      }
    }
  };
  for (const asset of ordered) if (!incoming.has(asset.id) && !depths.has(asset.id)) visit(asset.id);
  for (const asset of ordered) if (!depths.has(asset.id)) visit(asset.id);
  const rows = new Map<number, number>();
  return {
    title: "Tempera",
    icons,
    colors: [{ id: "connection", value: "#8b93a7" }],
    items: ordered.map((asset) => ({ id: asset.id, name: asset.name, icon: deviceOf(asset.asset_type), description: (asset.label_detail !== undefined ? [asset.label_detail] : [asset.address, asset.description]).filter((value): value is string => Boolean(value)).map(escapeHtml).join("<br/>") })),
    views: [{
      id: "assets", name: "Tempera",
      items: ordered.map((asset) => {
        const depth = depths.get(asset.id) ?? 0;
        const row = rows.get(depth) ?? 0;
        rows.set(depth, row + 1);
        return { id: asset.id, tile: asset.tile ?? { x: depth * 3, y: row * 3 }, labelHeight: 52 };
      }),
      connectors: edges.map((link) => ({ id: link.id, color: "connection", width: 2, description: link.label, anchors: [{ id: `${link.id}:from`, ref: { item: link.from_asset_id } }, { id: `${link.id}:to`, ref: { item: link.to_asset_id } }] })),
    }],
    fitToView: true,
  };
}
