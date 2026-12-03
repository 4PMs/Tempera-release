import { getLang, t } from "../i18n/index.ts";
import { getTimezone } from "../app/useTheme";

export function formatBytes(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return "";
  if (value < 1024) return `${Math.round(value)} B`;
  const units = ["KB", "MB", "GB"];
  let amount = value;
  let unit = units[0];
  for (let index = 0; amount >= 1024 && index < units.length - 1; index += 1) {
    amount /= 1024;
    unit = units[index + 1];
  }
  return `${amount.toFixed(1)} ${unit}`;
}

export function formatCount(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return "";
  return value.toLocaleString();
}

export function formatTokens(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return "";
  if (value < 1000) return `${Math.round(value)}`;
  return `${(value / 1000).toFixed(1).replace(/\.0$/, "")}k`;
}

/** HH:MM:SS.mmm in UTC, for reconstructing the order of events. "—" when there is no usable timestamp. */
export function formatClockMs(value?: string | number | null): string {
  const date = value ? new Date(value) : null;
  if (!date || Number.isNaN(date.getTime())) return "—";
  const pad = (n: number, length = 2) => String(n).padStart(length, "0");
  return `${pad(date.getUTCHours())}:${pad(date.getUTCMinutes())}:${pad(date.getUTCSeconds())}.${pad(date.getUTCMilliseconds(), 3)}`;
}

export function formatDateTime(value?: string | null): string {
  if (!value) return t("시간 정보 없음");
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return t("시간 정보 없음");
  const timezone = getTimezone();
  return `${new Intl.DateTimeFormat(getLang() === "en" ? "en-US" : "ko-KR", { timeZone: timezone, month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false }).format(date)} ${timezone}`;
}

export function formatRelativeTime(value?: string | null, now = Date.now()): string {
  const ko = getLang() === "ko";
  const unavailable = ko ? "시간 정보 없음" : "Time unavailable";
  if (!value) return unavailable;
  const timestamp = new Date(value).getTime();
  if (Number.isNaN(timestamp)) return unavailable;
  const seconds = Math.max(0, Math.round((now - timestamp) / 1000));
  if (seconds < 60) return ko ? "방금 전" : "just now";
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return ko ? `${minutes}분 전` : `${minutes}m ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return ko ? `${hours}시간 전` : `${hours}h ago`;
  const days = Math.round(hours / 24);
  return ko ? `${days}일 전` : `${days}d ago`;
}

/** "10-22 01:00:19" in the chosen timezone: the compact absolute time for table cells. The full form is `formatUtc`. */
export function formatCompactTime(value?: string | null, seconds = true): string {
  const date = value ? new Date(value) : null;
  if (!date || Number.isNaN(date.getTime())) return "—";
  const parts = new Intl.DateTimeFormat("en-GB", { timeZone: getTimezone(), month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", ...(seconds ? { second: "2-digit" } : {}), hour12: false }).formatToParts(date);
  const get = (type: string) => parts.find((part) => part.type === type)?.value ?? "";
  return `${get("month")}-${get("day")} ${get("hour")}:${get("minute")}${seconds ? `:${get("second")}` : ""}`;
}

export function formatDateTimeWithYear(value?: string | null): string {
  if (!value) return t("시간 정보 없음");
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return t("시간 정보 없음");
  const timezone = getTimezone();
  return `${new Intl.DateTimeFormat(getLang() === "en" ? "en-US" : "ko-KR", { timeZone: timezone, year: "numeric", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false }).format(date)} ${timezone}`;
}

export function summarizeLogText(value: string): string {
  let text = value;
  if (/%[0-9a-f]{2}/i.test(text)) {
    try { text = decodeURIComponent(text); } catch { /* preserve malformed input */ }
  }
  if (/<(?:iframe|script|html|body)\b/i.test(text)) return t("브라우저 요청 콘텐츠가 기록됨");
  text = text.replace(/\s+/g, " ").trim();
  return text.length > 220 ? `${text.slice(0, 217)}…` : text;
}

export { stepNo } from "./stepNo";

/** Short label for a run id: the 8-hex suffix of generated ids, otherwise the full id (never a cut-off tail). */
export function shortRunId(runId: string): string {
  return /-([0-9a-f]{8})-r\d+$/.exec(runId)?.[1] ?? runId;
}

/** A long Run id cut for a narrow place: the end is what tells two Runs apart (`...-J#14`), so it loses its beginning, never its end. */
export function runTail(runId: string, max = 28): string {
  const short = shortRunId(runId);
  return short.length > max ? `…${short.slice(-(max - 1))}` : short;
}

/** Full UTC timestamp, "2026-10-22 14:03:05 UTC". The console shows every time in UTC, never the viewer's zone. */
export function formatUtc(value?: string | number | null): string {
  const date = value == null || value === "" ? null : new Date(value);
  if (!date || Number.isNaN(date.getTime())) return "—";
  const timezone = getTimezone();
  return `${new Intl.DateTimeFormat(getLang() === "en" ? "en-US" : "ko-KR", { timeZone: timezone, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false }).format(date)} ${timezone}`;
}
