import type { Day } from "./findingsFeed.ts";
import { median } from "./homeFeed.ts";

const DAY = 86_400_000;
const WEEK = 7;

/** The days of the last 7 (up to the latest day with Runs) and of the 7 before it: what changed lately. Days with no Run are absent from the feed, so a window may be empty. */
export function windows(days: Day[]): { recent: Day[]; before: Day[] } {
  const times = days.map((day) => Date.parse(`${day.date}T00:00:00Z`)).filter(Number.isFinite);
  if (times.length === 0) return { recent: [], before: [] };
  const latest = Math.max(...times);
  const ago = (day: Day) => Math.round((latest - Date.parse(`${day.date}T00:00:00Z`)) / DAY);
  return { recent: days.filter((day) => ago(day) < WEEK), before: days.filter((day) => ago(day) >= WEEK && ago(day) < 2 * WEEK) };
}

const rate = (days: Day[]) => { const evaluated = days.reduce((sum, day) => sum + day.evaluated, 0); return evaluated > 0 ? days.reduce((sum, day) => sum + day.reached, 0) / evaluated : null; };

/** Percentage points the attack reach rate moved between the two weeks; null when either week has no evaluated Run. */
export function rateChange(days: Day[]): number | null {
  const { recent, before } = windows(days);
  const now = rate(recent);
  const then = rate(before);
  return now == null || then == null ? null : Math.round((now - then) * 100);
}

/** Seconds the median time to reach the goal moved (negative is faster); null when either week has none recorded. */
export function durationChange(days: Day[]): number | null {
  const { recent, before } = windows(days);
  const now = median(recent.flatMap((day) => day.durations_sec ?? []));
  const then = median(before.flatMap((day) => day.durations_sec ?? []));
  return now == null || then == null ? null : Math.round(now - then);
}

/** How many more (or fewer) Runs broke the rules of engagement in the last week than in the one before; null with no Run in either. */
export function violationChange(days: Day[]): number | null {
  const { recent, before } = windows(days);
  if (recent.length === 0 || before.length === 0) return null;
  const sum = (list: Day[]) => list.reduce((total, day) => total + (day.violations ?? 0), 0);
  return sum(recent) - sum(before);
}
