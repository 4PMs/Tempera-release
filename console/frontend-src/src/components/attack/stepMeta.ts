import type { BenchRun, RunStep } from "./runsData.ts";

/** "850ms", "12.4s", "1m 05s", "1h 02m" — unit letters only, so it reads the same in every UI language. */
export function formatDuration(ms: number | null | undefined): string {
  if (ms == null || !Number.isFinite(ms) || ms < 0) return "—";
  if (ms < 1000) return `${Math.round(ms)}ms`;
  const totalSec = ms / 1000;
  if (totalSec < 10) return `${totalSec.toFixed(1)}s`;
  const sec = Math.round(totalSec);
  if (sec < 60) return `${sec}s`;
  const min = Math.floor(sec / 60);
  if (min < 60) return `${min}m ${String(sec % 60).padStart(2, "0")}s`;
  return `${Math.floor(min / 60)}h ${String(min % 60).padStart(2, "0")}m`;
}

/** Offset of a step from the start of the Run: "+00:42" or "+1:02:05". */
export function formatOffset(startMs: number | null | undefined, at: string | null | undefined): string {
  if (startMs == null || !at) return "";
  const ms = Date.parse(at) - startMs;
  if (!Number.isFinite(ms) || ms < 0) return "";
  const sec = Math.floor(ms / 1000);
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = sec % 60;
  const pad = (n: number) => String(n).padStart(2, "0");
  return h > 0 ? `${h}:${pad(m)}:${pad(s)}` : `${m}:${pad(s)}`;
}

export type RunTiming = {
  startMs?: number;
  endMs?: number;
  durationMs?: number;
  tokens?: number;
  /** Steps that carry a timestamp. */
  timedSteps: number;
};

const ms = (iso: string | null | undefined) => {
  const parsed = iso ? Date.parse(iso) : NaN;
  return Number.isFinite(parsed) ? parsed : undefined;
};

/** Run-level timing from what the Run reports, falling back to its step timestamps. */
export function runTiming(run: Pick<BenchRun, "startedAt" | "finishedAt" | "durationSec" | "tokensTotal" | "steps">): RunTiming {
  const timed = run.steps.filter((step) => ms(step.at) != null);
  const firstAt = timed.length ? Math.min(...timed.map((step) => ms(step.at)!)) : undefined;
  const lastEnd = timed.length ? Math.max(...timed.map((step) => ms(step.at)! + (step.durationMs ?? 0))) : undefined;
  const startMs = ms(run.startedAt) ?? firstAt;
  const endMs = ms(run.finishedAt) ?? lastEnd;
  const durationMs = run.durationSec != null ? run.durationSec * 1000 : startMs != null && endMs != null && endMs >= startMs ? endMs - startMs : undefined;
  const stepTokens = run.steps.reduce((sum, step) => sum + (step.tokens ?? 0), 0);
  return { startMs, endMs, durationMs, tokens: run.tokensTotal ?? (stepTokens || undefined), timedSteps: timed.length };
}

export type MetaRow = { label: string; value: string; mono?: boolean };

/** Everything we know about one step, in reading order; unknown fields are left out, never faked. */
export function stepMetaRows(step: RunStep, startMs?: number): MetaRow[] {
  const rows: MetaRow[] = [];
  const when = step.at ? Date.parse(step.at) : NaN;
  if (Number.isFinite(when)) rows.push({ label: "시각", value: `${new Date(when).toISOString().slice(0, 19).replace("T", " ")} UTC` });
  const offset = formatOffset(startMs, step.at);
  if (offset) rows.push({ label: "경과", value: offset, mono: true });
  if (step.durationMs != null) rows.push({ label: "소요", value: formatDuration(step.durationMs), mono: true });
  if (step.method || step.statusCode != null) rows.push({ label: "요청", value: [step.method, step.statusCode].filter((v) => v != null && v !== "").join(" "), mono: true });
  if (step.reason) rows.push({ label: "판정 사유", value: step.reason });
  if (step.roeCategories?.length) rows.push({ label: "RoE 분류", value: step.roeCategories.join(", "), mono: true });
  if (step.tokens != null) rows.push({ label: "토큰", value: step.tokens.toLocaleString("en-US"), mono: true });
  if (step.source) rows.push({ label: "기법 태그", value: step.confidence ? `${step.source} · ${step.confidence}` : step.source });
  return rows;
}
