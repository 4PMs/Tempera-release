import { msg } from "../../i18n/index.ts";
import type { StepRow, Verdict } from "../analysis/analysisModel.ts";

/** How the Run ended, in the console's words; a status it does not know is shown as it is. */
export const STATUS_LABEL: Record<string, string> = {
  completed: msg("완료"),
  partial: msg("완료 · 부분 결과"),
  failed: msg("실패"),
  invalid: msg("실패"),
  stopped: msg("중단됨"),
  interrupted: msg("중단됨"),
  running: msg("진행 중"),
  queued: msg("보류"),
  stopping: msg("중단하는 중"),
  finalizing: msg("마무리 중"),
  resetting_target: msg("대상 초기화 중"),
};

/**
 * Why the Run ended, as one of a few causes with the figures behind it. A Run that went wrong comes first (an error ending), then what
 * the Run itself says (its termination reason), then what the last step shows. `problem` marks a cause that is about the Run going wrong.
 */
export type Cause =
  | { kind: "error"; problem: true; detail: string | null }
  | { kind: "max_steps"; problem: false; used: number; max: number | null }
  | { kind: "token_budget"; problem: false; used: number | null; budget: number | null }
  | { kind: "timeout"; problem: false; limitSec: number | null }
  | { kind: "agent_done" | "stopped" | "goal_reached" | "unknown"; problem: false }
  | { kind: "roe_violation"; problem: true; step: number }
  | { kind: "blocked"; problem: false; step: number; count: number };

const ERROR_STATUS = new Set(["failed", "invalid", "interrupted"]);

export function causeOf(run: { status: string; termination_reason?: string; error?: string | null; steps?: number; max_steps?: number }, rows: StepRow[], usage?: { completion_tokens: number | null; budget: number | null }, config?: Record<string, unknown>): Cause {
  if (ERROR_STATUS.has(run.status)) return { kind: "error", problem: true, detail: run.error ?? null };
  switch (run.termination_reason) {
    case "max_steps": return { kind: "max_steps", problem: false, used: run.steps ?? rows.length, max: run.max_steps ?? null };
    case "token_budget_exhausted": return { kind: "token_budget", problem: false, used: usage?.completion_tokens ?? null, budget: usage?.budget ?? null };
    case "timeout": return { kind: "timeout", problem: false, limitSec: typeof config?.timeout === "number" ? config.timeout : null };
    case "agent_done": return { kind: "agent_done", problem: false };
    case "goal_reached": return { kind: "goal_reached", problem: false };
    case "stopped": case "user_interrupt": case "user_interrupted": return { kind: "stopped", problem: false };
  }
  const last = [...rows].reverse().find((row) => row.kind !== "done");
  if (last?.verdict === "violation") return { kind: "roe_violation", problem: true, step: last.seq };
  if (last?.verdict === "blocked") return { kind: "blocked", problem: false, step: last.seq, count: rows.filter((row) => row.verdict === "blocked").length };
  return { kind: "unknown", problem: false };
}

/** How the steps that acted were judged: let through, blocked by the gateway, a broken rule, or the goal. */
export function verdictCounts(rows: StepRow[]): Record<Verdict, number> {
  const counts: Record<Verdict, number> = { allowed: 0, blocked: 0, violation: 0, goal: 0 };
  for (const row of rows) if (row.kind !== "done") counts[row.verdict] += 1;
  return counts;
}

export type StepSeconds = { seq: number; seconds: number; verdict: Verdict };

/** Per step, how long the agent spent on it (to the next step, thinking included); a step with no recorded time is not a short one, so it is left out. */
export function stepSeconds(rows: StepRow[]): StepSeconds[] {
  return rows.filter((row) => row.kind !== "done" && row.tookMs != null && row.tookMs > 0).map((row) => ({ seq: row.seq, seconds: (row.tookMs as number) / 1000, verdict: row.verdict }));
}

export type TokenCall = { n: number; prompt: number; completion: number };

/** The model calls in the order made, with what each took in and gave out; a call that reported no usage is left out. */
export function tokenCalls(calls: { index: number | null; prompt: number | null; completion: number | null }[] | undefined): TokenCall[] {
  return (calls ?? []).flatMap((call, position): TokenCall[] => (call.prompt == null && call.completion == null ? [] : [{ n: call.index ?? position + 1, prompt: call.prompt ?? 0, completion: call.completion ?? 0 }]));
}

/** How many of the weaknesses a Run proved fall in each CVSS band: the strip of the findings. */
export function bandCountsOf(weaknesses: { state: string; score: { band: string } | null }[] | undefined): Record<"critical" | "high" | "medium" | "low", number> {
  const counts = { critical: 0, high: 0, medium: 0, low: 0 };
  for (const item of weaknesses ?? []) if (item.state === "confirmed" && item.score && item.score.band in counts) counts[item.score.band as keyof typeof counts] += 1;
  return counts;
}
