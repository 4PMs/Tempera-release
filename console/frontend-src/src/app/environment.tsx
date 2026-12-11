import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { api } from "../api/client";
import type { BenchmarkKind } from "../components/benchmark-workers/benchmarkResult";
import { MOCK_DATA_ENABLED, MOCK_ENVIRONMENT_DESCRIPTORS, MOCK_ENVIRONMENTS } from "./mockData";

/** The scope that counts every environment together instead of one. */
export const ALL_ENVIRONMENTS = "__all__";
const STORAGE_KEY = "tempera-environment";
const RECENT_KEY = "tempera-environment-recent";
/** The environment a Run list must be limited to, or undefined when the console counts them together. */
export const environmentScope = (environment: string | null | undefined): string | undefined =>
  environment && environment !== ALL_ENVIRONMENTS ? environment : undefined;
/** Where the Run launch form remembers its target (see useRunForm). */
const RUN_TARGET_KEY = "tempera-target-environment";
const RECENT_MAX = 5;

/** The active target environment plus the list it was chosen from. */
export type EnvironmentState = {
  /** `null` until the list has loaded. */
  environments: string[] | null;
  /** The target system the console is looking at; null when there is none. */
  environment: string | null;
  /** Server-declared runtime adapter for the selected environment. */
  benchmarkKind: BenchmarkKind | null;
  /** Registered adapter of the selected environment. */
  adapter: string | null;
  metadataReady: boolean;
  /** Saved sidebar choice, usable for read-only preloading while the list is checked. */
  requestedEnvironment: string | null;
  /** Most recently chosen first. */
  recent: string[];
  select: (environment: string) => void;
  /** Load the list again, after one was registered or forgotten. */
  reload: () => void;
};

const EnvironmentContext = createContext<EnvironmentState>({ environments: null, environment: null, benchmarkKind: null, adapter: null, metadataReady: false, requestedEnvironment: null, recent: [], select: () => {}, reload: () => {} });

const readStored = () => { try { return localStorage.getItem(STORAGE_KEY) || ALL_ENVIRONMENTS; } catch { return ALL_ENVIRONMENTS; } };
const readRecent = (): string[] => { try { const list = JSON.parse(localStorage.getItem(RECENT_KEY) ?? "[]"); return Array.isArray(list) ? list.filter((item) => typeof item === "string") : []; } catch { return []; } };

/**
 * The target environments that have Findings and the one chosen in the sidebar. The choice survives reloads.
 * It lives above the Run list (ConsoleApp) because that list is fetched with this scope.
 */
export function useEnvironmentState(refreshKey: string | number = 0): EnvironmentState {
  const [findingEnvironments, setFindingEnvironments] = useState<string[] | null>(null);
  const [descriptors, setDescriptors] = useState<Array<{ name: string; logical_environment?: string; adapter?: string; benchmark_kind?: BenchmarkKind }> | null>(null);
  const [selected, setSelected] = useState(readStored);
  const [recent, setRecent] = useState(readRecent);
  const [reloads, setReloads] = useState(0);
  const reload = useCallback(() => setReloads((count) => count + 1), []);

  useEffect(() => {
    let stale = false;
    if (MOCK_DATA_ENABLED) {
      setFindingEnvironments(MOCK_ENVIRONMENTS);
      return () => { stale = true; };
    }
    api.getFindingEnvironments().then((list: string[]) => { if (!stale) setFindingEnvironments(list); }).catch(() => { if (!stale) setFindingEnvironments((current) => current ?? []); });
    return () => { stale = true; };
  }, [refreshKey, reloads]);

  useEffect(() => {
    let stale = false;
    if (MOCK_DATA_ENABLED) {
      setDescriptors(MOCK_ENVIRONMENT_DESCRIPTORS);
      return () => { stale = true; };
    }
    api.getEnvironments({ probe: false }).then((items: Array<{ name: string; logical_environment?: string; adapter?: string; benchmark_kind?: BenchmarkKind }>) => {
      if (!stale) setDescriptors(items);
    }).catch(() => { if (!stale) setDescriptors([]); });
    return () => { stale = true; };
  }, [refreshKey, reloads]);

  const environments = useMemo(() => findingEnvironments === null && descriptors === null ? null : [...new Set([...(findingEnvironments ?? []), ...(descriptors ?? []).map((item) => item.logical_environment || item.name)])], [findingEnvironments, descriptors]);
  const environment = environments == null ? null : selected === ALL_ENVIRONMENTS && environments.length > 0 ? ALL_ENVIRONMENTS : environments.includes(selected) ? selected : (environments[0] ?? null);
  const descriptor = descriptors?.find((item) => item.name === environment || item.logical_environment === environment);
  const benchmarkKind = descriptor?.adapter === "benchmark-worker" ? descriptor.benchmark_kind ?? null : null;
  const select = useCallback((next: string) => {
    setSelected(next);
    setRecent((current) => {
      const updated = [next, ...current.filter((item) => item !== next)].slice(0, RECENT_MAX);
      try { localStorage.setItem(RECENT_KEY, JSON.stringify(updated)); } catch { /* storage unavailable */ }
      return updated;
    });
    try {
      localStorage.setItem(STORAGE_KEY, next);
      // A new Run starts against the environment being looked at; the launch form falls back to its first target when the name is not one of its own.
      if (next !== ALL_ENVIRONMENTS) localStorage.setItem(RUN_TARGET_KEY, next);
    } catch { /* storage unavailable: the choice lasts for this session */ }
  }, []);
  const value = useMemo(() => ({ environments, environment, benchmarkKind, adapter: descriptor?.adapter ?? null, metadataReady: descriptors !== null, requestedEnvironment: selected || null, recent, select, reload }), [environments, environment, benchmarkKind, descriptor, descriptors, selected, recent, select, reload]);
  return value;
}

/**
 * Publishes the environment scope to the pages below. The state is owned by ConsoleApp, because the Run list it
 * filters is fetched there — above where this provider sits in the tree.
 */
export function EnvironmentProvider({ value, children }: { value: EnvironmentState; children: ReactNode }) {
  return <EnvironmentContext.Provider value={value}>{children}</EnvironmentContext.Provider>;
}

export const useEnvironment = () => useContext(EnvironmentContext);
