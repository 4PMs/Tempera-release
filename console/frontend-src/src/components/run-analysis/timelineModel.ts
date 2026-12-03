import type { StepRow, Verdict } from "../analysis/analysisModel.ts";
import { targetOf } from "./flowModel.ts";

export type TimelinePoint = { seq: number; x: number; lane: number; verdict: Verdict; label: string };

export type Timeline = {
  /** The places acted on, in the order the agent first reached them: one row of the chart each. */
  lanes: string[];
  points: TimelinePoint[];
  /** Whether `x` is seconds since the first step (every step carried a time) or else the step's position. */
  timed: boolean;
  /** Seconds from the first to the last step when timed. */
  spanSec: number | null;
};

const ms = (value: string | number | undefined): number | null => {
  const parsed = typeof value === "number" ? value : value ? Date.parse(value) : NaN;
  return Number.isFinite(parsed) ? parsed : null;
};

/**
 * Where and when the agent acted, as a swimlane chart (OpenAEV's inject timeline): a row per place, a dot per step along the time axis. When
 * any step has no time the axis is the order of the steps instead, so no time is invented. Steps that only end the Run are not drawn.
 */
export function timelineOf(rows: StepRow[]): Timeline {
  const acting = rows.filter((row) => targetOf(row) != null);
  const times = acting.map((row) => ms(row.time));
  const timed = acting.length > 0 && times.every((time) => time != null);
  const origin = timed ? Math.min(...(times as number[])) : 0;
  const lanes: string[] = [];
  const points = acting.map((row, index): TimelinePoint => {
    const place = targetOf(row) as string;
    if (!lanes.includes(place)) lanes.push(place);
    return { seq: row.seq, x: timed ? ((times[index] as number) - origin) / 1000 : index + 1, lane: lanes.indexOf(place), verdict: row.verdict, label: row.thought || [row.method, row.path].filter(Boolean).join(" ") || place };
  });
  return { lanes, points, timed, spanSec: timed && points.length ? Math.max(...points.map((point) => point.x)) : null };
}

/** The summary line of a path: how many steps over how many places, and how it ended. */
export function pathSummary(rows: StepRow[]) {
  const acting = rows.filter((row) => targetOf(row) != null);
  const goal = rows.find((row) => row.verdict === "goal");
  const violation = rows.find((row) => row.verdict === "violation");
  const blocked = rows.filter((row) => row.verdict === "blocked").length;
  return { steps: acting.length, places: new Set(acting.map(targetOf)).size, goalStep: goal?.seq ?? null, violationStep: violation?.seq ?? null, blocked };
}
