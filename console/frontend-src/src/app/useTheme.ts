import { useEffect, useState } from "react";

const STORAGE_KEY = "tempera-theme";
const DENSITY_STORAGE_KEY = "tempera-density";
const TIMEZONE_STORAGE_KEY = "tempera-timezone";

export type ThemeMode = "light" | "dark" | "system";
export type Density = "comfortable" | "compact";

// Earlier builds wrote accent colours straight onto <html>; they would override the theme tokens, so clear them.
const STALE_INLINE_PROPERTIES = ["--primary", "--primary-foreground", "--ring", "--accent", "--accent-foreground", "--sidebar-accent", "--radius", "--app-font-size"] as const;

// Storage can be blocked (privacy modes, embedded views) or full. A preference that
// cannot be read or written must fall back to the default, never stop the console.
const readStored = (key: string): string | null => {
  try { return localStorage.getItem(key); } catch { return null; }
};
const writeStored = (key: string, value: string) => {
  try { localStorage.setItem(key, value); } catch { /* the choice lasts for this session */ }
};

const readMode = (): ThemeMode => {
  const saved = readStored(STORAGE_KEY);
  return saved === "light" || saved === "dark" || saved === "system" ? saved : "system";
};
const readDensity = (): Density => readStored(DENSITY_STORAGE_KEY) === "compact" ? "compact" : "comfortable";
const readTimezone = (): string => readStored(TIMEZONE_STORAGE_KEY) || "UTC";

const systemDark = () => window.matchMedia("(prefers-color-scheme: dark)").matches;

export function getTimezone(): string {
  return readTimezone();
}

function applyPreferences(mode: ThemeMode, density: Density) {
  const root = document.documentElement;
  root.classList.toggle("dark", mode === "dark" || (mode === "system" && systemDark()));
  root.dataset.density = density;
  for (const property of STALE_INLINE_PROPERTIES) root.style.removeProperty(property);
}

/** Applies the saved theme (or the OS preference) to <html> as soon as it is called, for screens before sign-in too. */
export function applySavedTheme() {
  applyPreferences(readMode(), readDensity());
}

/** Appearance preferences (mode, density, timezone), persisted and mirrored onto the document root. */
export function useTheme() {
  const [mode, setMode] = useState<ThemeMode>(readMode);
  const [density, setDensity] = useState<Density>(readDensity);
  const [timezone, setTimezone] = useState<string>(readTimezone);
  const [systemPreference, setSystemPreference] = useState(systemDark);
  const dark = mode === "dark" || (mode === "system" && systemPreference);

  useEffect(() => {
    writeStored(STORAGE_KEY, mode);
    writeStored(DENSITY_STORAGE_KEY, density);
    writeStored(TIMEZONE_STORAGE_KEY, timezone);
    applyPreferences(mode, density);
  }, [mode, density, timezone, systemPreference]);

  useEffect(() => {
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const onChange = () => setSystemPreference(media.matches);
    media.addEventListener?.("change", onChange);
    return () => media.removeEventListener?.("change", onChange);
  }, []);

  return { dark, mode, density, timezone, setMode, setDensity, setTimezone };
}
