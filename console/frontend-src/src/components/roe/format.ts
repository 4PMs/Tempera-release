const pad = (n: number) => String(n).padStart(2, "0");

/** A time as the other analysis tables write it: month-day and hour:minute, `11-10 22:00`. An empty or unreadable one is a dash. */
export function shortTime(value?: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return `${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

/** A month and a day, `11-10`. */
export function shortDay(value?: string | null): string {
  const text = shortTime(value);
  return text === "—" ? text : text.slice(0, 5);
}

/** A period as one short line that stays on one line: `11-10 ~ 11-30`, with the year only when the two ends are in different years. */
export function periodText(from?: string | null, until?: string | null): string {
  if (!from && !until) return "—";
  const a = from ? new Date(from) : null;
  const b = until ? new Date(until) : null;
  const years = a && b && !Number.isNaN(a.getTime()) && !Number.isNaN(b.getTime()) && a.getFullYear() !== b.getFullYear();
  const side = (date: Date | null, raw?: string | null) => (date && !Number.isNaN(date.getTime()) ? `${years ? `${String(date.getFullYear()).slice(2)}-` : ""}${shortDay(raw)}` : "—");
  return `${side(a, from)} ~ ${side(b, until)}`;
}
