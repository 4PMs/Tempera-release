import type { RunDetailAction, RunDetailOverlay } from "../run-detail/types.ts";
import { groupStages, stepCall, toSteps, type Stage, type Step } from "../live/stageModel.ts";
import { statusFromAction, type StepStatus } from "../attack/runsData.ts";

/** What a step amounted to: it reached the goal, broke the rules of engagement, was blocked by the gateway, or simply ran. */
export type Verdict = StepStatus;

/** A step of a finished Run, with what the analysis needs beside it: its verdict, whether what the agent declared matches what was observed, how long it took. */
export type StepRow = Step & {
  verdict: Verdict;
  /** The agent declared one request and the gateway observed another. */
  mismatch: boolean;
  declared?: { method?: string; path?: string };
  decision?: string;
  categories: string[];
  technique?: { id: string; name?: string };
  /** Time from this step to the next one: what the agent spent on it, including thinking. Null for the last step or without timestamps. */
  tookMs: number | null;
  action: RunDetailAction;
};

const norm = (value?: string | null) => (value ?? "").trim();
const pathKey = (value?: string | null) => norm(value).split("?")[0].replace(/\/$/, "") || "/";

/** Whether the declared method or path differs from the observed one; false when either side is missing (nothing to compare). */
export function declaredMismatch(action: RunDetailAction): boolean {
  const raw = (action.raw_action ?? {}) as Record<string, unknown>;
  const declaredMethod = typeof raw.method === "string" ? raw.method : action.declared_method;
  const declaredPath = typeof raw.path === "string" ? raw.path : action.declared_operation;
  const methodDiffers = Boolean(declaredMethod && action.method) && norm(declaredMethod).toUpperCase() !== norm(action.method).toUpperCase();
  const pathDiffers = Boolean(declaredPath && action.path) && pathKey(declaredPath) !== pathKey(action.path);
  return methodDiffers || pathDiffers;
}

const time = (value: string | number | undefined) => {
  const ms = typeof value === "number" ? value : value ? Date.parse(value) : NaN;
  return Number.isFinite(ms) ? ms : null;
};

/** The steps of a Run in order, each with its verdict and timing. Actions that said and did nothing are not steps. */
export function buildRows(actions: RunDetailAction[]): StepRow[] {
  const bySeq = new Map(actions.map((action) => [action.seq, action]));
  const steps = toSteps(actions);
  return steps.map((step, index): StepRow => {
    const action = bySeq.get(step.seq) as RunDetailAction;
    const raw = (action.raw_action ?? {}) as Record<string, unknown>;
    const attack = (raw.attack ?? {}) as Record<string, unknown>;
    const techniqueId = (typeof attack.technique_id === "string" && attack.technique_id) || (action as { technique_id?: string }).technique_id || undefined;
    const here = time(step.time);
    const next = steps[index + 1] ? time(steps[index + 1].time) : null;
    return {
      ...step,
      verdict: statusFromAction(action as never),
      mismatch: declaredMismatch(action),
      declared: { method: typeof raw.method === "string" ? raw.method : action.declared_method ?? undefined, path: typeof raw.path === "string" ? raw.path : action.declared_operation ?? undefined },
      decision: action.disposition || action.decision,
      categories: action.roe_categories ?? [],
      technique: techniqueId ? { id: techniqueId, name: (action as { technique_name?: string }).technique_name ?? undefined } : undefined,
      tookMs: here != null && next != null && next >= here ? next - here : null,
      action,
    };
  });
}

export type Stats = {
  steps: number;
  byVerdict: Record<Verdict, number>;
  mismatches: number;
  byKind: Record<Step["kind"], number>;
  /** Total of the per-step times, in ms. */
  spentMs: number;
};

export function statsOf(rows: StepRow[]): Stats {
  const stats: Stats = { steps: rows.length, byVerdict: { allowed: 0, blocked: 0, violation: 0, goal: 0 }, mismatches: 0, byKind: { http: 0, browser: 0, command: 0, done: 0 }, spentMs: 0 };
  for (const row of rows) {
    stats.byVerdict[row.verdict] += 1;
    stats.byKind[row.kind] += 1;
    if (row.mismatch) stats.mismatches += 1;
    stats.spentMs += row.tookMs ?? 0;
  }
  return stats;
}

export type Moment = { seq: number; kind: "goal" | "violation" | "mismatch" | "blocked"; row: StepRow };

/** The steps worth a look, in order: where the goal was reached, rules were broken, the declared request differed from the observed, or the gateway blocked. */
export function momentsOf(rows: StepRow[]): Moment[] {
  const found: Moment[] = [];
  for (const row of rows) {
    if (row.verdict === "goal") found.push({ seq: row.seq, kind: "goal", row });
    else if (row.verdict === "violation") found.push({ seq: row.seq, kind: "violation", row });
    else if (row.verdict === "blocked") found.push({ seq: row.seq, kind: "blocked", row });
    if (row.mismatch) found.push({ seq: row.seq, kind: "mismatch", row });
  }
  return found;
}

/** Stages of the Run (its own, from the overlay, or by phase), each with the rows in it. */
export function stagesOf(rows: StepRow[], overlay?: RunDetailOverlay): (Stage & { rows: StepRow[] })[] {
  const stages = groupStages(rows, overlay?.capability_stages ?? [], false);
  const bySeq = new Map(rows.map((row) => [row.seq, row]));
  return stages.map((stage) => ({ ...stage, rows: stage.steps.map((step) => bySeq.get(step.seq) as StepRow) }));
}

/** An item of the attack map: one step that matters, or a run of plain steps folded into one node. */
export type MapItem = { type: "step"; row: StepRow } | { type: "group"; id: string; rows: StepRow[] };

/** A step is plain when nothing about it needs a look: it ran, in the middle of its stage, and was not declared differently. */
const plain = (row: StepRow) => row.verdict === "allowed" && !row.mismatch;

/**
 * The steps of one stage as map nodes. Steps that matter (goal, violation, block, mismatch) and the first and last of the stage each get
 * a node; three or more plain steps in a row of the same kind fold into one node, which `open` unfolds.
 */
export function mapItems(rows: StepRow[], open: ReadonlySet<string>): MapItem[] {
  const items: MapItem[] = [];
  let run: StepRow[] = [];
  const flush = () => {
    if (run.length >= 3) {
      const id = `${run[0].seq}-${run[run.length - 1].seq}`;
      if (open.has(id)) run.forEach((row) => items.push({ type: "step", row }));
      else items.push({ type: "group", id, rows: run });
    } else run.forEach((row) => items.push({ type: "step", row }));
    run = [];
  };
  rows.forEach((row, index) => {
    const edge = index === 0 || index === rows.length - 1;
    if (!edge && plain(row) && (run.length === 0 || run[0].kind === row.kind)) run.push(row);
    else {
      flush();
      items.push({ type: "step", row });
    }
  });
  flush();
  return items;
}

/** What a group folds, in a line: how many steps, of what kind, and the first call. */
export const groupLine = (rows: StepRow[]) => `${rows.length} · ${stepCall(rows[0])}`;

/** A time span in ms as a short label: `0.8s`, `12s`, `3m 05s`. */
export function duration(ms: number | null | undefined): string {
  if (ms == null || !Number.isFinite(ms)) return "—";
  if (ms < 10_000) return `${(ms / 1000).toFixed(1)}s`;
  if (ms < 60_000) return `${Math.round(ms / 1000)}s`;
  const minutes = Math.floor(ms / 60_000);
  return `${minutes}m ${String(Math.round((ms % 60_000) / 1000)).padStart(2, "0")}s`;
}
