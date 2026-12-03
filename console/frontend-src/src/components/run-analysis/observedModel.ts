import type { StepRow, Verdict } from "../analysis/analysisModel.ts";

export type StatusClass = "2xx" | "3xx" | "4xx" | "5xx" | "none";
export type Range = { from: number; to: number };
export type ObservedFilter = { verdicts: ReadonlySet<Verdict>; classes: ReadonlySet<StatusClass>; query: string; range: Range | null };
export type Bucket = Range & { counts: Record<Verdict, number>; total: number };

const at = (row: StepRow): number | null => {
  const value = typeof row.time === "number" ? row.time : row.time ? Date.parse(row.time) : NaN;
  return Number.isFinite(value) ? value : null;
};

export const statusClassOf = (status: number | undefined | null): StatusClass => (status == null ? "none" : status >= 500 ? "5xx" : status >= 400 ? "4xx" : status >= 300 ? "3xx" : status >= 200 ? "2xx" : "none");

/** What the gateway or the browser recorded: a step that acted. The step that only ends the Run records nothing. */
export const observed = (rows: StepRow[]): StepRow[] => rows.filter((row) => row.kind !== "done");

/** The records over time, as many equal slices as asked for between the first and the last, each counted by how it was judged: the shape of the Run at a glance. */
export function bucketsOf(rows: StepRow[], count = 24): Bucket[] {
  const timed = rows.map((row) => ({ row, time: at(row) })).filter((item): item is { row: StepRow; time: number } => item.time != null);
  if (timed.length === 0) return [];
  const first = Math.min(...timed.map((item) => item.time));
  const last = Math.max(...timed.map((item) => item.time));
  const slices = last === first ? 1 : Math.min(count, timed.length);
  const width = last === first ? 1 : (last - first) / slices;
  const buckets: Bucket[] = Array.from({ length: slices }, (_, index) => ({ from: first + index * width, to: first + (index + 1) * width, counts: { goal: 0, violation: 0, blocked: 0, allowed: 0 }, total: 0 }));
  // The last slice includes the last record, so a window over it holds what the histogram counted in it.
  buckets[slices - 1].to = last + 1;
  for (const { row, time } of timed) {
    const bucket = buckets[Math.min(Math.floor((time - first) / width), slices - 1)];
    bucket.counts[row.verdict] += 1;
    bucket.total += 1;
  }
  return buckets;
}

/** The records that pass every filter: a verdict and a status class each narrow to the ones chosen (none chosen is all), the window keeps a span of time, the search reads the call, the thought and the reason. */
export function filterObserved(rows: StepRow[], filter: ObservedFilter): StepRow[] {
  const needle = filter.query.trim().toLowerCase();
  return rows.filter((row) => {
    if (filter.verdicts.size > 0 && !filter.verdicts.has(row.verdict)) return false;
    if (filter.classes.size > 0 && !filter.classes.has(statusClassOf(row.status))) return false;
    if (filter.range) { const time = at(row); if (time == null || time < filter.range.from || time >= filter.range.to) return false; }
    return !needle || `${row.method ?? ""} ${row.path ?? ""} ${row.target ?? ""} ${row.command ?? ""} ${row.thought ?? ""} ${row.reason ?? ""} ${row.status ?? ""}`.toLowerCase().includes(needle);
  });
}

const quote = (text: string) => `'${text.replace(/'/g, `'\''`)}'`;

/** The request as a curl command, to run again by hand; null for a step that was not an HTTP request. */
export function curlOf(row: StepRow, host = "http://target"): string | null {
  if (row.kind !== "http" || !row.path) return null;
  const method = (row.method ?? "GET").toUpperCase();
  const url = /^https?:\/\//i.test(row.path) ? row.path : `${host.replace(/\/$/, "")}${row.path.startsWith("/") ? "" : "/"}${row.path}`;
  return `curl -X ${method} ${quote(url)}`;
}
