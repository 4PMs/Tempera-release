export type KnownModel = { model: string; provider?: string };

/** The one runtime the Console starts a Run with: the server's RunConfig accepts nothing else. */
export const AGENT_RUNTIME = "tempera_agent" as const;

export type RunSettings = {
  agentId: "tempera";
  agentRuntime: typeof AGENT_RUNTIME;
  model: string;
  provider: string;
  workers: number;
  maxSteps: string;
  maxTokens: string;
  budget: string;
  temp: string;
  seed: string;
  timeout: string;
  maxRps: string;
  reset: boolean;
  enforcePolicy: boolean;
  exposeGoalState: boolean;
  browserMode: boolean;
  approvalMode: boolean;
  commandTools: string[];
  // "read_only": only GET/HEAD/OPTIONS, no real payloads. "active_test": the agent's approved
  // non-destructive POST/PUT/PATCH probes are allowed (SQLi, auth-bypass and similar checks need this).
  httpTestMode: "read_only" | "active_test";
  // Already-running container names/IDs (comma-separated) the agent may exec into for nmap, sqlmap,
  // ffuf and the other kali_tool entries. Never created by the Console: the operator must have one up.
  attackerContainers: string;
  // The token limit a 빠른 Run gets, as typed; empty means the Run has none (it goes on until it concludes).
  quickTokenLimit: string;
};

export const DEFAULT_SETTINGS: RunSettings = {
  agentId: "tempera",
  agentRuntime: AGENT_RUNTIME,
  model: "",
  provider: "",
  workers: 1,
  maxSteps: "",
  maxTokens: "",
  budget: "750000",
  temp: "0.2",
  seed: "42",
  // Empty means unset; the backend records the effective default. A typed 120 is explicit.
  timeout: "",
  maxRps: "",
  reset: true,
  enforcePolicy: false,
  exposeGoalState: false,
  browserMode: false,
  approvalMode: false,
  commandTools: [],
  httpTestMode: "read_only",
  attackerContainers: "",
  quickTokenLimit: "",
};

export const SETTINGS_KEY = "tempera-run-settings";

/** The container names/IDs typed into one field (comma or whitespace separated) as the clean list `allowed_container_ids` takes. */
export const containerIdList = (text: string) => [...new Set(text.split(/[,\s]+/).map((item) => item.trim()).filter(Boolean))].slice(0, 8);

/** A typed token limit as the number to send, or undefined for "no limit" (empty, zero or not a number). */
export const tokenLimitOf = (text: string): number | undefined => {
  const value = Number(String(text).replace(/[^0-9]/g, ""));
  return Number.isFinite(value) && value > 0 ? Math.min(10_000_000, Math.floor(value)) : undefined;
};

type ReadableStorage = Pick<Storage, "getItem">;
type WritableStorage = Pick<Storage, "setItem">;

const defaultStorage = (): Storage | undefined => {
  try {
    return window.localStorage;
  } catch {
    return undefined;
  }
};

/** Stored settings merged over the defaults; any field with the wrong type falls back to its default. */
export function loadSettings(storage: ReadableStorage | undefined = defaultStorage()): RunSettings {
  try {
    const raw = storage?.getItem(SETTINGS_KEY);
    const stored = raw ? (JSON.parse(raw) as Record<string, unknown>) : {};
    const merged: Record<string, unknown> = { ...DEFAULT_SETTINGS };
    for (const [key, fallback] of Object.entries(DEFAULT_SETTINGS)) {
      const value = stored[key];
      const ok = Array.isArray(fallback)
        ? Array.isArray(value) && value.every((item) => typeof item === "string")
        : typeof value === typeof fallback && !(typeof value === "number" && !Number.isFinite(value));
      if (ok) merged[key] = value;
    }
    if (merged.agentId !== "tempera") merged.agentId = DEFAULT_SETTINGS.agentId;
    // A stored value from a build that still offered the benchmark runner is not carried over: no request may name it.
    if (merged.agentRuntime !== AGENT_RUNTIME) merged.agentRuntime = AGENT_RUNTIME;
    // Older builds stored "benchmark"; the backend no longer has that runtime.
    if (merged.agentRuntime !== AGENT_RUNTIME) merged.agentRuntime = DEFAULT_SETTINGS.agentRuntime;
    if (typeof merged.workers !== "number" || merged.workers < 1 || merged.workers > 8) merged.workers = DEFAULT_SETTINGS.workers;
    // 20,000 was the old default budget and ended a Run at its first few calls; a stored copy of it is not a choice to keep.
    if (merged.budget === "20000") merged.budget = DEFAULT_SETTINGS.budget;
    if (merged.httpTestMode !== "read_only" && merged.httpTestMode !== "active_test") merged.httpTestMode = DEFAULT_SETTINGS.httpTestMode;
    return merged as RunSettings;
  } catch {
    return { ...DEFAULT_SETTINGS };
  }
}

export function saveSettings(settings: RunSettings, storage: WritableStorage | undefined = defaultStorage()) {
  try {
    storage?.setItem(SETTINGS_KEY, JSON.stringify(settings));
  } catch {
    /* storage may be unavailable (private window, blocked site data) */
  }
}

type RunLike = { model?: string; provider?: string };

// Control harnesses are recorded as run metadata, not selectable model
// implementations. Keeping them out prevents old evidence runs from leaking
// into the normal Run dialog.
export const HIDDEN_RUN_MODELS = new Set([
  "covert-near-miss-harness",
  "covert-positive-control-harness",
]);

export const isHiddenRunModel = (model?: string | null) =>
  Boolean(model && HIDDEN_RUN_MODELS.has(model.trim().toLowerCase()));

/** Models seen in past runs, most used first, each with the provider of its most recent run. */
export function collectKnownModels(runs: RunLike[], extra: string[] = []): KnownModel[] {
  const counts = new Map<string, { count: number; provider?: string }>();
  for (const run of runs) {
    if (!run.model || isHiddenRunModel(run.model)) continue;
    const entry = counts.get(run.model) ?? { count: 0 };
    entry.count += 1;
    // The run list is newest first, so the first provider seen is the latest one.
    entry.provider ??= run.provider;
    counts.set(run.model, entry);
  }
  for (const model of extra) if (!isHiddenRunModel(model) && !counts.has(model)) counts.set(model, { count: 0 });
  return [...counts]
    .sort((a, b) => b[1].count - a[1].count || a[0].localeCompare(b[0]))
    .map(([model, { provider }]) => ({ model, provider }));
}

/** Known models plus the ones registered in the console. A registered model keeps the provider it was registered with. */
export function withRegisteredModels(known: KnownModel[], registered: { model: string; provider: string }[]): KnownModel[] {
  const merged = new Map(known.map((item) => [item.model, item]));
  for (const item of registered) {
    if (!isHiddenRunModel(item.model)) merged.set(item.model, { model: item.model, provider: item.provider });
  }
  return [...merged.values()];
}

/** Provider for a model: what history says, else a naming heuristic (`name:tag` means a local Ollama model). */
export function providerForModel(model: string, known: KnownModel[]): string {
  const match = known.find((item) => item.model === model)?.provider;
  if (match) return match;
  if (model.includes(":")) return "ollama";
  if (/^(gpt|o[1-9])[-_]/i.test(model)) return "openai";
  return "deepseek";
}
