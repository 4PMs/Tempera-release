import type { Day } from "./findingsFeed.ts";

const DAY = 86_400_000;
export type Point = { date: string; value: number };

const iso = (ms: number) => new Date(ms).toISOString().slice(0, 10);
const at = (date: string) => Date.parse(`${date}T00:00:00Z`);

/** The last `span` days up to `now` (UTC dates, oldest first), each with how many of `times` fall on it. Days with none are 0, so a line does not skip them. */
export function countByDay(times: (string | null | undefined)[], span: number, now: number): Point[] {
  const counts = new Map<string, number>();
  for (const time of times) {
    const date = time?.slice(0, 10);
    if (date) counts.set(date, (counts.get(date) ?? 0) + 1);
  }
  return Array.from({ length: span }, (_, index) => {
    const date = iso(now - (span - 1 - index) * DAY);
    return { date, value: counts.get(date) ?? 0 };
  });
}

/** Historical evidence stays visible when the selected records predate today. */
export function historyByDay(times: (string | null | undefined)[], span = 14): Point[] {
  const valid = times.filter((time): time is string => typeof time === "string" && Number.isFinite(Date.parse(time)));
  if (valid.length === 0) return [];
  return countByDay(valid, span, Math.max(...valid.map((time) => Date.parse(time))));
}

/** The sum of the last 7 points and of the 7 before them: what a figure was this week and the week before. */
export function weekPair(points: Point[]): { last: number; before: number } {
  const sum = (part: Point[]) => part.reduce((total, point) => total + point.value, 0);
  return { last: sum(points.slice(-7)), before: sum(points.slice(-14, -7)) };
}

const lastDate = (days: Day[]) => Math.max(...days.map((day) => at(day.date)));

/** One value of the daily feed (`reached` or `evaluated`) for the last `span` days up to the feed's latest day, zero where there was no Run. */
export function dailySeries(days: Day[], pick: "reached" | "evaluated", span = 14): Point[] {
  if (days.length === 0) return [];
  const end = lastDate(days);
  const byDate = new Map(days.map((day) => [day.date, day[pick]]));
  return Array.from({ length: span }, (_, index) => {
    const date = iso(end - (span - 1 - index) * DAY);
    return { date, value: byDate.get(date) ?? 0 };
  });
}

/** The share of attacks that got through over the 7 days up to each of the last `span` days (percent): a line that does not jump between 0 and 100 the way a single day does. */
export function rollingRate(days: Day[], span = 14): Point[] {
  if (days.length === 0) return [];
  const end = lastDate(days);
  return Array.from({ length: span }, (_, index) => {
    const day = end - (span - 1 - index) * DAY;
    const window = days.filter((item) => at(item.date) <= day && day - at(item.date) < 7 * DAY);
    const evaluated = window.reduce((sum, item) => sum + item.evaluated, 0);
    const reached = window.reduce((sum, item) => sum + item.reached, 0);
    return { date: iso(day), value: evaluated > 0 ? Math.round((reached / evaluated) * 100) : 0 };
  });
}
