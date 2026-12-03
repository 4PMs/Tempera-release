/** Reads `key` from a query string; falls back when it is missing or not one of `allowed`. */
export function readUrlParam(search: string, key: string, fallback: string, allowed?: readonly string[]): string {
  const value = new URLSearchParams(search).get(key);
  if (value === null || value === "") return fallback;
  return allowed && !allowed.includes(value) ? fallback : value;
}

/** Returns a new query string with `key` set; the key is dropped when the value equals the default. Other keys are kept. */
export function withUrlParam(search: string, key: string, value: string, fallback: string): string {
  const params = new URLSearchParams(search);
  if (value === fallback || value === "") params.delete(key);
  else params.set(key, value);
  const next = params.toString();
  return next ? `?${next}` : "";
}
