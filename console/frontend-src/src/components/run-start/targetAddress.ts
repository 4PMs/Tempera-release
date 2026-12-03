/**
 * The address a Run is aimed at, taken from what the console already holds: a registered environment's own address, or the address of one of its
 * assets. An asset is written the way people write them (`10.0.0.5`, `10.0.0.5:3000`, `shop.lab`), so it is completed with the scheme (and the port,
 * when it is the environment's own host) of the environment it belongs to.
 */
export type PickableAsset = { id: string; name: string; asset_type?: string | null; address?: string | null };

export function assetAddress(address: string, baseUrl?: string | null): string {
  const text = address.trim();
  if (/^https?:\/\//i.test(text)) return text.replace(/\/+$/, "");
  let base: URL | null = null;
  try { base = baseUrl ? new URL(baseUrl) : null; } catch { base = null; }
  const scheme = base ? base.protocol.replace(":", "") : "http";
  const hostOnly = text.split("/")[0];
  // an asset on the environment's own host, written without a port, is reached on the environment's port
  if (base && base.port && !/:\d+$/.test(hostOnly) && hostOnly.toLowerCase() === base.hostname.toLowerCase()) return `${scheme}://${hostOnly}:${base.port}${text.slice(hostOnly.length)}`.replace(/\/+$/, "");
  return `${scheme}://${text}`.replace(/\/+$/, "");
}

/** The assets that can be aimed at (those with an address), filtered by what was typed in the search box. */
export function matchingAssets(assets: PickableAsset[], query: string): PickableAsset[] {
  const q = query.trim().toLowerCase();
  return assets.filter((asset) => Boolean(asset.address?.trim()) && (!q || `${asset.name} ${asset.asset_type ?? ""} ${asset.address}`.toLowerCase().includes(q)));
}
