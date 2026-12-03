import type { RunWeaknesses } from "../analysis/useRunAnalysis.ts";

export type Weakness = RunWeaknesses["weaknesses"][number];
export type Band = "critical" | "high" | "medium" | "low";
export type StateFilter = "all" | "confirmed" | "not_reached";

/** The CVSS v3.1 base metrics, each with the word for its value: what Tenable's Severity Metrics and SysReptor's vector editor spell out. */
const METRICS: { key: string; label: string; values: Record<string, string> }[] = [
  { key: "AV", label: "공격 경로", values: { N: "네트워크", A: "인접", L: "로컬", P: "물리" } },
  { key: "AC", label: "공격 복잡도", values: { L: "낮음", H: "높음" } },
  { key: "PR", label: "필요 권한", values: { N: "불필요", L: "낮음", H: "높음" } },
  { key: "UI", label: "사용자 개입", values: { N: "불필요", R: "필요" } },
  { key: "S", label: "영향 범위", values: { U: "변경 없음", C: "변경됨" } },
  { key: "C", label: "기밀성", values: { N: "없음", L: "낮음", H: "높음" } },
  { key: "I", label: "무결성", values: { N: "없음", L: "낮음", H: "높음" } },
  { key: "A", label: "가용성", values: { N: "없음", L: "낮음", H: "높음" } },
];

export type VectorMetric = { key: string; label: string; value: string; /** Whether this value is the worst the metric can take, for the emphasis. */ worst: boolean };

/** A CVSS vector (CVSS:3.1/AV:N/…) as its metrics in words; a metric the vector lacks, or a vector that is not CVSS, is left out. */
export function vectorMetrics(vector: string | null | undefined): VectorMetric[] {
  if (!vector) return [];
  const parts = new Map(vector.split("/").map((part) => part.split(":") as [string, string]).filter((pair) => pair.length === 2));
  return METRICS.flatMap(({ key, label, values }) => {
    const code = parts.get(key);
    const value = code ? values[code] : undefined;
    const order = Object.keys(values);
    // Attack path, complexity, privileges and interaction are worst when low or absent; the three impacts when high.
    const worstCode = ["C", "I", "A"].includes(key) ? "H" : key === "S" ? "C" : key === "AV" ? "N" : key === "UI" ? "N" : order.includes("N") ? "N" : "L";
    return code && value ? [{ key, label, value, worst: code === worstCode }] : [];
  });
}

export const sortWeaknesses = (items: Weakness[]): Weakness[] => [...items].sort((a, b) => Number(b.state === "confirmed") - Number(a.state === "confirmed") || (b.score?.value ?? -1) - (a.score?.value ?? -1) || a.id.localeCompare(b.id));

export const bandOf = (item: Weakness): Band | null => (item.score ? (item.score.band as Band) : null);

/** The weaknesses that pass the filters, in the order they are listed: the state first, then the band, then a search of the id and the name. */
export function filterWeaknesses(items: Weakness[], state: StateFilter, bands: ReadonlySet<Band>, query: string): Weakness[] {
  const needle = query.trim().toLowerCase();
  return sortWeaknesses(items).filter((item) => (state === "all" || (state === "confirmed" ? item.state === "confirmed" : item.state !== "confirmed")) && (bands.size === 0 || (bandOf(item) != null && bands.has(bandOf(item) as Band))) && (!needle || `${item.id} ${item.name ?? ""} ${item.owasp?.id ?? ""}`.toLowerCase().includes(needle)));
}

/** How many weaknesses sit in each band (those with a score), for the summary. */
export function bandTally(items: Weakness[]): Record<Band, number> {
  const tally: Record<Band, number> = { critical: 0, high: 0, medium: 0, low: 0 };
  for (const item of items) { const band = bandOf(item); if (band) tally[band] += 1; }
  return tally;
}
