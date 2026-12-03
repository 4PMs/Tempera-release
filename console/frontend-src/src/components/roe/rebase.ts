const DAY = 86_400_000;
const pad = (n: number) => String(n).padStart(2, "0");

/** A local date-time as the editor writes it (`2026-11-10T22:00`) shifted by whole days; anything that is not one is left as it is. */
export function shiftLocal(value: string, days: number): string {
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(value)) return value;
  const date = new Date(`${value}:00`);
  const moved = new Date(date.getTime() + days * DAY);
  return `${moved.getFullYear()}-${pad(moved.getMonth() + 1)}-${pad(moved.getDate())}T${pad(moved.getHours())}:${pad(moved.getMinutes())}`;
}

type Dated = { valid_from: string; valid_until: string; exceptions?: { from: string; until: string }[]; test_cases?: { at: string }[] };

/**
 * A template's dates moved so its period starts today and keeps its length, its exceptions and the times of its tests keeping their place
 * inside it. The hours stay as they were. A template written in November would otherwise be over by the time it is opened.
 */
export function rebase<T extends Dated>(form: T, now: Date): T {
  const start = new Date(form.valid_from);
  if (Number.isNaN(start.getTime())) return form;
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const first = new Date(start.getFullYear(), start.getMonth(), start.getDate()).getTime();
  const days = Math.round((today - first) / DAY);
  return {
    ...form,
    valid_from: shiftLocal(form.valid_from, days),
    valid_until: shiftLocal(form.valid_until, days),
    ...(form.exceptions ? { exceptions: form.exceptions.map((item) => ({ ...item, from: shiftLocal(item.from, days), until: shiftLocal(item.until, days) })) } : {}),
    ...(form.test_cases ? { test_cases: form.test_cases.map((test) => ({ ...test, at: shiftLocal(test.at, days) })) } : {}),
  };
}

/** Whole days a period lasts, rounded up. */
export function daysOf(from: string, until: string): number {
  const span = new Date(until).getTime() - new Date(from).getTime();
  return Number.isNaN(span) || span <= 0 ? 0 : Math.ceil(span / DAY);
}
