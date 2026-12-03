import { useSyncExternalStore } from "react";

/**
 * The console-wide time range. One choice at the top of every analysis page instead of a period picker per page.
 * A preset is relative to now ("last 1 hour"); "all" is no limit; an absolute range is a fixed window from one
 * instant to another, down to the second, written `abs:<fromMs>:<toMs>` so it stays one comparable string.
 */
export type Preset = "15m" | "1h" | "4h" | "24h" | "7d" | "30d" | "all";
export type AbsoluteRange = `abs:${number}:${number}`;
export type TimeRange = Preset | AbsoluteRange;

export const PRESETS: Preset[] = ["15m", "1h", "4h", "24h", "7d", "30d", "all"];
export const DEFAULT_TIME_RANGE: TimeRange = "all";

const MINUTE = 60 * 1000;
const HOUR = 60 * MINUTE;
const SPAN_MS: Record<Exclude<Preset, "all">, number> = { "15m": 15 * MINUTE, "1h": HOUR, "4h": 4 * HOUR, "24h": 24 * HOUR, "7d": 7 * 24 * HOUR, "30d": 30 * 24 * HOUR };

const ABSOLUTE = /^abs:(\d+):(\d+)$/;

export const absoluteRange = (from: number, to: number): AbsoluteRange => `abs:${Math.min(from, to)}:${Math.max(from, to)}`;
export const isPreset = (value: string): value is Preset => (PRESETS as string[]).includes(value);

/** The two ends of an absolute range, or undefined for a preset. */
export function absoluteBounds(range: TimeRange): { from: number; to: number } | undefined {
  const match = ABSOLUTE.exec(range);
  return match ? { from: Number(match[1]), to: Number(match[2]) } : undefined;
}

export function isValidRange(value: string): value is TimeRange {
  const bounds = absoluteBounds(value as TimeRange);
  return isPreset(value) || (bounds != null && bounds.to >= bounds.from);
}

/** Earliest instant the range includes (ms since epoch), or null for no limit. */
export function rangeStart(range: TimeRange, now = Date.now()): number | null {
  if (range === "all") return null;
  const bounds = absoluteBounds(range);
  return bounds ? bounds.from : now - SPAN_MS[range as Exclude<Preset, "all">];
}

/** Latest instant the range includes, or null when it runs up to now. */
export function rangeEnd(range: TimeRange): number | null {
  return absoluteBounds(range)?.to ?? null;
}

/** Whether a timestamp falls in the range. A missing or unparsable time is kept only when the range is unlimited. */
export function inRange(value: string | null | undefined, range: TimeRange, now = Date.now()): boolean {
  const start = rangeStart(range, now);
  const end = rangeEnd(range);
  if (start == null && end == null) return true;
  const at = value ? Date.parse(value) : NaN;
  return Number.isFinite(at) && (start == null || at >= start) && (end == null || at <= end);
}

/** Runs started inside the range. A Run that has not finished is always kept: hiding live work would hide the thing to watch. */
export function filterRunsByRange<R extends { started_at?: string | null }>(runs: R[], range: TimeRange, isLive: (run: R) => boolean, now = Date.now()): R[] {
  if (range === "all") return runs;
  return runs.filter((run) => isLive(run) || inRange(run.started_at, range, now));
}

/** ISO instant for the API's `since`, or undefined for no limit. */
export function rangeSince(range: TimeRange, now = Date.now()): string | undefined {
  const start = rangeStart(range, now);
  return start == null ? undefined : new Date(start).toISOString();
}

/** ISO instant for the API's `until`, or undefined when the range runs up to now. */
export function rangeUntil(range: TimeRange): string | undefined {
  const end = rangeEnd(range);
  return end == null ? undefined : new Date(end).toISOString();
}

/** What the API takes for a range: `{ since, until }` with the missing ends left out. */
export function rangeQuery(range: TimeRange, now = Date.now()): { since?: string; until?: string } {
  return { since: rangeSince(range, now), until: rangeUntil(range) };
}

// ---- wall-clock time in a named time zone (the console shows and takes times in the chosen zone)

type Wall = { year: number; month: number; day: number; hour: number; minute: number; second: number };

/** The wall-clock fields of an instant in `timeZone`. */
export function wallTime(ms: number, timeZone: string): Wall {
  const parts = new Intl.DateTimeFormat("en-GB", { timeZone, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" }).formatToParts(new Date(ms));
  const get = (type: string) => Number(parts.find((part) => part.type === type)?.value);
  return { year: get("year"), month: get("month"), day: get("day"), hour: get("hour"), minute: get("minute"), second: get("second") };
}

/** The instant whose wall clock in `timeZone` reads `wall` (the earlier one when a clock change makes it ambiguous). */
export function fromWallTime(wall: Wall, timeZone: string): number {
  const asUtc = Date.UTC(wall.year, wall.month - 1, wall.day, wall.hour, wall.minute, wall.second);
  let guess = asUtc;
  // The zone's offset depends on the instant, so settle on it in two passes.
  for (let pass = 0; pass < 2; pass += 1) {
    const seen = wallTime(guess, timeZone);
    guess += asUtc - Date.UTC(seen.year, seen.month - 1, seen.day, seen.hour, seen.minute, seen.second);
  }
  return guess;
}

const STORAGE_KEY = "tempera-time-range";
const listeners = new Set<() => void>();

function read(): TimeRange {
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (saved && isValidRange(saved)) return saved;
  } catch {
    /* storage can be blocked; fall through to the default */
  }
  return DEFAULT_TIME_RANGE;
}

let current: TimeRange = typeof localStorage === "undefined" ? DEFAULT_TIME_RANGE : read();

export function getTimeRange(): TimeRange {
  return current;
}

export function setTimeRange(next: TimeRange): void {
  if (next === current) return;
  current = next;
  try {
    localStorage.setItem(STORAGE_KEY, next);
  } catch {
    /* a range that is not remembered is still fine for this session */
  }
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useTimeRange(): TimeRange {
  return useSyncExternalStore(subscribe, getTimeRange, getTimeRange);
}
