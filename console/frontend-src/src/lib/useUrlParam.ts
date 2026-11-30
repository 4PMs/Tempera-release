import { useCallback, useState } from "react";
import { readUrlParam, withUrlParam } from "./urlParams";

/** Sets several query params together before another detail view mounts. */
export function writeUrlParams(entries: Record<string, string>) {
  let search = window.location.search;
  for (const [key, value] of Object.entries(entries)) search = withUrlParam(search, key, value, "");
  window.history.replaceState(window.history.state, "", `${window.location.pathname}${search}${window.location.hash}`);
}

/** State mirrored into the query string (replaceState, so filters do not fill the back-button history). */
export function useUrlParam<T extends string = string>(key: string, fallback: T, allowed?: readonly T[]): [T, (value: T) => void] {
  const [value, setValue] = useState<T>(() => readUrlParam(window.location.search, key, fallback, allowed) as T);
  const update = useCallback((next: T) => {
    setValue(next);
    const search = withUrlParam(window.location.search, key, next, fallback);
    window.history.replaceState(window.history.state, "", `${window.location.pathname}${search}${window.location.hash}`);
  }, [key, fallback]);
  return [value, update];
}
