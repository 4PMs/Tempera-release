import { useSyncExternalStore } from "react";
import { en } from "./en.ts";
import { translate, type Lang } from "./translate.ts";

export type { Lang };

/**
 * Korean source text is the translation key: `t("대시보드")`. English comes from
 * `en.ts`; anything without an entry falls back to the Korean original, so a
 * missing translation never breaks a screen (i18n.test.mjs reports gaps).
 */
const STORAGE_KEY = "tempera-lang";
const listeners = new Set<() => void>();

function read(): Lang {
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (saved === "ko" || saved === "en") return saved;
  } catch {
    /* storage can be blocked; fall through to the default */
  }
  return "ko";
}

let current: Lang = read();
if (typeof document !== "undefined") document.documentElement.lang = current;

export function getLang(): Lang {
  return current;
}

export function setLang(next: Lang): void {
  if (next === current) return;
  current = next;
  try {
    localStorage.setItem(STORAGE_KEY, next);
  } catch {
    /* non-persistent language choice is still fine for this session */
  }
  if (typeof document !== "undefined") document.documentElement.lang = next;
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** Subscribe a component (use once near the root) so the tree re-renders on a language switch. */
export function useLang(): Lang {
  return useSyncExternalStore(subscribe, getLang, getLang);
}

/** Translate at call time; `{name}` placeholders are filled from `params`. */
export function t(text: string, params?: Record<string, string | number>): string {
  return translate(current, en, text, params);
}

/**
 * Wraps a module-level table of `msg("…")` values so each lookup is translated at read
 * time. Lets existing `LABELS.key` call sites follow the language without edits.
 */
export function localized<T extends Record<string, string>>(table: T): T {
  return new Proxy(table, {
    get: (target, key, receiver) => {
      const value = Reflect.get(target, key, receiver);
      return typeof value === "string" ? t(value) : value;
    },
  });
}

/** Marks a string in module-level data for extraction; render it with `t(value)`. */
export const msg = (text: string): string => text;
