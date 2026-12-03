export type Lang = "ko" | "en";

/** Pure translation core (no React/DOM) so it can be unit-tested under plain Node. */
export function translate(lang: Lang, dict: Record<string, string>, text: string, params?: Record<string, string | number>): string {
  const base = lang === "en" ? (dict[text] ?? text) : text;
  return params ? base.replace(/\{(\w+)\}/g, (match, key: string) => (key in params ? String(params[key]) : match)) : base;
}
