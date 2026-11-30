import { objectiveFor } from "./weaknessCatalog.ts";

/**
 * A Run defined by its assets instead of a predefined scenario: what the reader types (one asset per line, a goal), and what is wrong with it
 * before the server is asked. The rules are the server's own (backend/adhoc.py): an asset is an http(s) host address, and every asset has to be
 * on the host of the environment the Run is aimed at, because that is the only place the gateway forwards to.
 */
export type Asset = { scheme: string; host: string; port: number | null; path: string };
export type AdhocDraft = { goal: string; assets: string; forbidden: string; weaknesses?: string[] };
export const GOAL_LIMIT = 2000;
export const MAX_ASSETS = 32;

/** One entry per line; commas work too, so a list pasted from elsewhere is taken as it comes. */
export const entriesOf = (text: string): string[] => [...new Set(text.split(/[\n,]+/).map((entry) => entry.trim()).filter(Boolean))];

const HOST = /^[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$/;

/** `host`, `host:port`, `http(s)://host[:port][/path]`; null when it is none of those. */
export function parseAsset(entry: string): Asset | null {
  const text = entry.trim();
  if (!text || /\s/.test(text)) return null;
  let url: URL;
  try { url = new URL(text.includes("://") ? text : `http://${text}`); } catch { return null; }
  const scheme = url.protocol.replace(":", "");
  if ((scheme !== "http" && scheme !== "https") || !url.hostname || !HOST.test(url.hostname)) return null;
  return { scheme, host: url.hostname.toLowerCase(), port: url.port ? Number(url.port) : null, path: url.pathname.replace(/\/+$/, "") };
}

export const assetText = (asset: Asset) => `${asset.scheme}://${asset.host}${asset.port ? `:${asset.port}` : ""}${asset.path}`;

export type AdhocProblem = { id: "no-goal" | "goal-too-long" | "no-assets" | "too-many" | "no-environment" | `bad:${string}` | `outside:${string}` | `forbidden-outside:${string}`; level: "blocked" };

/** Everything that keeps a definition from starting. `environmentUrl` is the registered environment's address; empty when none is chosen. */
export function adhocProblems(draft: AdhocDraft, environmentUrl: string): AdhocProblem[] {
  const found: AdhocProblem[] = [];
  const objective = objectiveFor(draft.weaknesses ?? [], draft.goal);
  if (!objective) found.push({ id: "no-goal", level: "blocked" });
  else if (objective.length > GOAL_LIMIT) found.push({ id: "goal-too-long", level: "blocked" });
  const assets = entriesOf(draft.assets);
  if (assets.length === 0) found.push({ id: "no-assets", level: "blocked" });
  if (assets.length > MAX_ASSETS) found.push({ id: "too-many", level: "blocked" });
  const home = environmentUrl ? parseAsset(environmentUrl) : null;
  for (const [entries, prefix] of [[assets, ""], [entriesOf(draft.forbidden), "forbidden-"]] as const) {
    for (const entry of entries) {
      const asset = parseAsset(entry);
      if (!asset) found.push({ id: `bad:${entry}`, level: "blocked" });
      else if (home && asset.host !== home.host) found.push({ id: `${prefix}outside:${asset.host}` as AdhocProblem["id"], level: "blocked" });
    }
  }
  return found.filter((problem, index) => found.findIndex((other) => other.id === problem.id) === index);
}

/** The assets in the form a Run is started with: what is in scope, and what is off limits. */
export const adhocSpec = (draft: AdhocDraft) => ({ goal: objectiveFor(draft.weaknesses ?? [], draft.goal), assets: entriesOf(draft.assets), forbidden: entriesOf(draft.forbidden) });

/** The assets as a list the page shows: each with whether it is in scope or off limits. */
export function adhocTargets(draft: AdhocDraft): Array<{ entry: string; state: "included" | "forbidden"; valid: boolean }> {
  return [
    ...entriesOf(draft.assets).map((entry) => ({ entry, state: "included" as const, valid: parseAsset(entry) !== null })),
    ...entriesOf(draft.forbidden).map((entry) => ({ entry, state: "forbidden" as const, valid: parseAsset(entry) !== null })),
  ];
}
