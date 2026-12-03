import { useEffect, useState } from "react";

const STORAGE_KEY = "tempera-run-bookmarks";
const CHANGE_EVENT = "tempera-run-bookmarks-changed";

const readBookmarks = (): Set<string> => {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    const values = raw ? JSON.parse(raw) : [];
    return new Set(Array.isArray(values) ? values.filter((value): value is string => typeof value === "string") : []);
  } catch { return new Set(); }
};

export function useRunBookmarks() {
  const [bookmarks, setBookmarks] = useState<Set<string>>(() => typeof window === "undefined" ? new Set() : readBookmarks());
  useEffect(() => {
    const refresh = () => setBookmarks(readBookmarks());
    window.addEventListener("storage", refresh);
    window.addEventListener(CHANGE_EVENT, refresh);
    return () => { window.removeEventListener("storage", refresh); window.removeEventListener(CHANGE_EVENT, refresh); };
  }, []);
  const toggle = (runId: string) => {
    const next = new Set(bookmarks);
    if (next.has(runId)) next.delete(runId); else next.add(runId);
    setBookmarks(next);
    try { window.localStorage.setItem(STORAGE_KEY, JSON.stringify([...next])); window.dispatchEvent(new Event(CHANGE_EVENT)); } catch { /* storage unavailable */ }
  };
  return { bookmarks, isBookmarked: (runId: string) => bookmarks.has(runId), toggle };
}
