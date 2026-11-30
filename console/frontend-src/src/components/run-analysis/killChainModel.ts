import { TACTICS, TECHNIQUE_BY_ID } from "../attack/attackData.ts";
import type { StepRow, Verdict } from "../analysis/analysisModel.ts";
import { targetOf } from "./flowModel.ts";

/** One line of the attack timeline: a tactic of the ATT&CK kill chain, or the steps that name no technique. */
export type Lane = { id: string; label: string };
/** One step placed on the timeline: `index` is its place in the Run (0 for the first step shown), `lane` the line it sits on. */
export type Mark = { seq: number; index: number; lane: string; verdict: Verdict };
/** `by` says what the lines are: the ATT&CK tactics, or (when the Run recorded few techniques) the places the agent acted on. */
export type Timeline = { lanes: Lane[]; marks: Mark[]; by: "tactic" | "target" };

export const NO_TECHNIQUE = "none";
const ORDER = new Map(TACTICS.map((tactic, index) => [tactic.id, index]));

/** The tactic a technique serves, as the kill chain orders them: the earliest one when it serves several. A sub-technique takes its parent's. */
export function tacticOf(techniqueId: string | undefined): string | null {
  if (!techniqueId) return null;
  const known = TECHNIQUE_BY_ID.get(techniqueId.split(".")[0]);
  const ids = (known?.tactics ?? []).filter((id) => ORDER.has(id)).sort((a, b) => (ORDER.get(a) as number) - (ORDER.get(b) as number));
  return ids[0] ?? null;
}

/**
 * The Run as a timeline: every step in the order it happened, set on a line. Normally the line is the ATT&CK tactic of the step's technique, in the
 * order of the kill chain, and a tactic with no step is not drawn. A Run that recorded a technique for fewer than half of its steps would put
 * most of them on one line that says nothing, so it is laid out by the place each step acted on instead, in the order the places were first reached.
 */
export const MAX_PLACES = 8;

export function buildTimeline(rows: StepRow[], tacticName: (id: string) => string, noTechnique: string, others: (count: number) => string = (count) => `+${count}`): Timeline {
  const tactics = rows.map((row) => tacticOf(row.technique?.id));
  if (rows.length > 0 && tactics.filter(Boolean).length * 2 < rows.length) {
    // Only the places the agent went to most keep a line of their own: a line for every file it touched once would be a hundred lines.
    const places = rows.map((row) => targetOf(row) ?? "—");
    const counts = new Map<string, number>();
    for (const place of places) counts.set(place, (counts.get(place) ?? 0) + 1);
    const kept = new Set([...counts].sort((a, b) => b[1] - a[1]).slice(0, MAX_PLACES).map(([place]) => place));
    const lanes: Lane[] = [];
    const marks: Mark[] = rows.map((row, index) => {
      const lane = kept.has(places[index]) ? places[index] : "other";
      if (lane !== "other" && !lanes.some((item) => item.id === lane)) lanes.push({ id: lane, label: lane });
      return { seq: row.seq, index, lane, verdict: row.verdict };
    });
    const more = counts.size - kept.size;
    if (more > 0) lanes.push({ id: "other", label: others(more) });
    return { lanes, marks, by: "target" };
  }
  const used = new Set<string>();
  const marks: Mark[] = rows.map((row, index) => {
    const lane = tactics[index] ?? NO_TECHNIQUE;
    used.add(lane);
    return { seq: row.seq, index, lane, verdict: row.verdict };
  });
  const lanes: Lane[] = TACTICS.filter((tactic) => used.has(tactic.id)).map((tactic) => ({ id: tactic.id, label: tacticName(tactic.id) }));
  if (used.has(NO_TECHNIQUE)) lanes.push({ id: NO_TECHNIQUE, label: noTechnique });
  return { lanes, marks, by: "tactic" };
}

/** `m:ss` from the first step to this one; null when either has no time. */
export function offsetLabel(time: string | number | undefined, start: string | number | undefined): string | null {
  const at = typeof time === "number" ? time : time ? Date.parse(time) : NaN;
  const from = typeof start === "number" ? start : start ? Date.parse(start) : NaN;
  if (!Number.isFinite(at) || !Number.isFinite(from)) return null;
  const seconds = Math.max(0, Math.round((at - from) / 1000));
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}
