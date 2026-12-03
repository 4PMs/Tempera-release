import type { StreamMessage } from "./packetInvestigation";

/** Minimal slice of RunDetailAction the session view needs, so this module stays dependency-free. */
export type StepLike = { seq: number; timestamp?: string | number; method?: string; path?: string };

export type HttpPart = {
  kind: "request" | "response";
  startLine: string;
  method?: string;
  path?: string;
  status?: number;
  reason?: string;
  headers: [string, string][];
  body: string;
};

export type ParsedBody =
  | { type: "empty" }
  | { type: "json"; value: unknown; text: string }
  | { type: "form"; pairs: [string, string][] }
  | { type: "text"; text: string };

export type Exchange =
  | { kind: "http"; id: string; request?: StreamMessage; requestHttp?: HttpPart; response?: StreamMessage; responseHttp?: HttpPart }
  | { kind: "raw"; id: string; message: StreamMessage };

const REQUEST = /^([A-Z]{3,8}) (\S+) HTTP\/\d(?:\.\d)?$/;
const RESPONSE = /^HTTP\/\d(?:\.\d)? (\d{3})(?: (.*))?$/;
const SENSITIVE = /pass(word|wd)?|secret|token|authorization|cookie|api[-_]?key|credential|jwt|session/i;

export const isSensitiveKey = (key: string) => SENSITIVE.test(key);

export function parseHttp(text: string): HttpPart | undefined {
  const split = /\r?\n\r?\n/.exec(text);
  const head = split ? text.slice(0, split.index) : text;
  const body = split ? text.slice(split.index + split[0].length) : "";
  const [first, ...rest] = head.split(/\r?\n/);
  const request = REQUEST.exec(first);
  const response = request ? null : RESPONSE.exec(first);
  if (!request && !response) return undefined;
  const headers = rest.filter(Boolean).map((line): [string, string] => {
    const at = line.indexOf(":");
    return at < 0 ? [line, ""] : [line.slice(0, at).trim(), line.slice(at + 1).trim()];
  });
  return request
    ? { kind: "request", startLine: first, method: request[1], path: request[2], headers, body }
    : { kind: "response", startLine: first, status: Number(response![1]), reason: response![2] ?? "", headers, body };
}

export const headerOf = (part: HttpPart | undefined, name: string) => part?.headers.find(([key]) => key.toLowerCase() === name)?.[1];

export function parseBody(part?: HttpPart): ParsedBody {
  const body = part?.body.trim() ?? "";
  if (!part || !body) return { type: "empty" };
  const type = (headerOf(part, "content-type") ?? "").toLowerCase();
  if (type.includes("json") || /^[[{]/.test(body)) {
    try { return { type: "json", value: JSON.parse(body), text: body }; } catch { /* truncated or not JSON */ }
  }
  if (type.includes("x-www-form-urlencoded")) return { type: "form", pairs: [...new URLSearchParams(body).entries()] };
  return { type: "text", text: part.body };
}

function jsonKeys(value: unknown, into: string[]) {
  if (Array.isArray(value)) value.forEach((item) => jsonKeys(item, into));
  else if (value && typeof value === "object") for (const [key, child] of Object.entries(value)) { into.push(key); jsonKeys(child, into); }
}

/** Header and body field names that look like credentials, so the UI can flag them. */
export function sensitiveFields(part?: HttpPart): string[] {
  if (!part) return [];
  const names = part.headers.map(([key]) => key);
  const body = parseBody(part);
  if (body.type === "json") jsonKeys(body.value, names);
  if (body.type === "form") names.push(...body.pairs.map(([key]) => key));
  return [...new Set(names.filter(isSensitiveKey))];
}

/** Pair each HTTP request with the next response; anything else stays a raw message. */
export function buildExchanges(messages: StreamMessage[]): Exchange[] {
  const result: Exchange[] = [];
  let pending: Extract<Exchange, { kind: "http" }> | undefined;
  for (const message of messages) {
    const http = parseHttp(message.packet.payload_text ?? "");
    const id = String(message.packet.index);
    if (http?.kind === "request") {
      pending = { kind: "http", id, request: message, requestHttp: http };
      result.push(pending);
    } else if (http?.kind === "response") {
      if (pending && !pending.response) pending.response = message;
      else result.push({ kind: "http", id, response: message, responseHttp: http });
      if (pending && pending.response === message) pending.responseHttp = http;
      pending = undefined;
    } else result.push({ kind: "raw", id, message });
  }
  return result;
}

export function toEpoch(value?: string | number | null): number | undefined {
  if (value == null || value === "") return undefined;
  const numeric = typeof value === "number" ? value : Number(value);
  // Numbers are epoch seconds or milliseconds; ISO strings always parse to milliseconds.
  if (Number.isFinite(numeric)) return numeric > 1e11 ? numeric / 1000 : numeric;
  const parsed = Date.parse(String(value));
  return Number.isNaN(parsed) ? undefined : parsed / 1000;
}

const normalizePath = (value?: string) => {
  if (!value) return "";
  if (/^https?:\/\//.test(value)) {
    try { const url = new URL(value); return url.pathname + url.search; } catch { /* fall through */ }
  }
  return value;
};

/** Agent step that most likely produced this HTTP request: same method and path, nearest in time. */
export function linkStep<T extends StepLike>(exchange: Exchange, steps: T[], tolerance = 30): T | undefined {
  if (exchange.kind !== "http" || !exchange.requestHttp || !exchange.request) return undefined;
  const { method, path } = exchange.requestHttp;
  const at = exchange.request.packet.timestamp ?? undefined;
  const matches = steps.filter((step) => (step.method ?? "").toUpperCase() === method && (normalizePath(step.path) === path || normalizePath(step.path).split("?")[0] === path?.split("?")[0]));
  const timed = matches
    .map((step) => ({ step, gap: at != null && toEpoch(step.timestamp) != null ? Math.abs(toEpoch(step.timestamp)! - at) : undefined }))
    .filter((entry) => entry.gap != null && entry.gap <= tolerance)
    .sort((a, b) => a.gap! - b.gap!);
  if (timed.length > 0) return timed[0].step;
  return matches.length === 1 && toEpoch(matches[0].timestamp) == null ? matches[0] : undefined;
}
