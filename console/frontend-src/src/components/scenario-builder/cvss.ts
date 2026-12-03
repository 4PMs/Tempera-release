/**
 * CVSS 3.1 base score from a vector string (`CVSS:3.1/AV:N/AC:L/PR:N/UI:R/S:C/C:L/I:L/A:N`), the way the specification computes it. The catalogue gives a vector
 * for each weakness it knows; the score is what a reader compares, so it is worked out here instead of being stored twice.
 */
const AV: Record<string, number> = { N: 0.85, A: 0.62, L: 0.55, P: 0.2 };
const AC: Record<string, number> = { L: 0.77, H: 0.44 };
const UI: Record<string, number> = { N: 0.85, R: 0.62 };
const CIA: Record<string, number> = { H: 0.56, L: 0.22, N: 0 };
const PR_UNCHANGED: Record<string, number> = { N: 0.85, L: 0.62, H: 0.27 };
const PR_CHANGED: Record<string, number> = { N: 0.85, L: 0.68, H: 0.5 };

/** The specification's round-up to one decimal, immune to floating point noise. */
function roundUp(value: number): number {
  const scaled = Math.round(value * 100000);
  return scaled % 10000 === 0 ? scaled / 100000 : (Math.floor(scaled / 10000) + 1) / 10;
}

export function cvssScore(vector: string | undefined | null): number | null {
  if (!vector) return null;
  const metrics = Object.fromEntries(vector.split("/").slice(1).map((part) => part.split(":") as [string, string]));
  const changed = metrics["S"] === "C";
  const pr = (changed ? PR_CHANGED : PR_UNCHANGED)[metrics["PR"] ?? ""];
  const av = AV[metrics["AV"] ?? ""], ac = AC[metrics["AC"] ?? ""], ui = UI[metrics["UI"] ?? ""];
  const c = CIA[metrics["C"] ?? ""], i = CIA[metrics["I"] ?? ""], a = CIA[metrics["A"] ?? ""];
  if ([pr, av, ac, ui, c, i, a].some((value) => value === undefined)) return null;
  const iss = 1 - (1 - c!) * (1 - i!) * (1 - a!);
  const impact = changed ? 7.52 * (iss - 0.029) - 3.25 * (iss - 0.02) ** 15 : 6.42 * iss;
  if (impact <= 0) return 0;
  const exploitability = 8.22 * av! * ac! * pr! * ui!;
  return roundUp(Math.min(changed ? 1.08 * (impact + exploitability) : impact + exploitability, 10));
}

export type Band = "none" | "low" | "medium" | "high" | "critical";
export const bandOf = (score: number): Band => (score === 0 ? "none" : score < 4 ? "low" : score < 7 ? "medium" : score < 9 ? "high" : "critical");
export const BAND_LABEL: Record<Band, string> = { none: "없음", low: "낮음", medium: "중간", high: "높음", critical: "치명적" };
/** The severity colours of tokens.md: critical red, high orange, medium blue, low grey. */
export const BAND_TEXT: Record<Band, string> = { none: "text-muted-foreground", low: "text-muted-foreground", medium: "text-info", high: "text-warning", critical: "text-destructive" };
