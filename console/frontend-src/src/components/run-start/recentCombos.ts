export type RecentCombo = { scenarios: string[]; models: string[] };

const KEY = "tempera-recent-run-combos";
const MAX = 5;

const sameSet = (a: string[], b: string[]) => a.length === b.length && a.every((item) => b.includes(item));
const isStrings = (value: unknown): value is string[] => Array.isArray(value) && value.every((item) => typeof item === "string");

export function loadRecentCombos(): RecentCombo[] {
  try {
    const parsed: unknown = JSON.parse(window.localStorage.getItem(KEY) || "[]");
    if (!Array.isArray(parsed)) return [];
    return parsed.filter((item): item is RecentCombo => Boolean(item) && isStrings(item.scenarios) && isStrings(item.models) && item.scenarios.length > 0 && item.models.length > 0).slice(0, MAX);
  } catch {
    return [];
  }
}

/** Newest first; starting the same scenarios and models again moves it to the top instead of duplicating it. */
export function recordRecentCombo(combo: RecentCombo): RecentCombo[] {
  const next = [combo, ...loadRecentCombos().filter((item) => !(sameSet(item.scenarios, combo.scenarios) && sameSet(item.models, combo.models)))].slice(0, MAX);
  try { window.localStorage.setItem(KEY, JSON.stringify(next)); } catch { /* storage may be unavailable */ }
  return next;
}
